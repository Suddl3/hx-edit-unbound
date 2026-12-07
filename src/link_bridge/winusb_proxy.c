/* winusb_proxy.c - a WinUSB.dll for HX Edit Unbound's copy of HX Edit (docs/LINK_SHARING.md).

HX Edit 3.82 is a 32-bit program with libusb 1.0.21 inside it, and that libusb loads WinUSB with LoadLibraryA("WinUSB").
Placed next to the program, this DLL loads instead of Windows' own. It forwards all 37 functions of the real
%SystemRoot%\SysWOW64\winusb.dll. On the Floor's editor interface (VID 0E41, PID 4248/4249/424A) it also shares the link:

  - HX Edit's OUT transfers pass through unchanged.
  - The proxy does the real IN reads itself and splits each transfer into frames. A frame addressed to the bridge range
    (host 0x10F0..0x10F3) goes to the local pipe; the rest, in its original grouping, completes HX Edit's oldest pending
    read the way the kernel would (OVERLAPPED.Internal/InternalHigh, then the event).
  - A client on the pipe (\\.\pipe\hx-unbound-floor-link, this user only) sends whole frames from the bridge range. Each
    one goes out as one OUT transfer, one at a time.
  - It fails closed. An IN transfer that doesn't parse goes to HX Edit unchanged, and so does an HX Edit frame from the
    bridge range. In both cases the client is dropped, the bridge's open streams get a FIN, and the pipe goes away for
    good. Frames for the bridge range are still kept from HX Edit.

Environment (tests and diagnostics):
  HXU_REAL_WINUSB        the WinUSB to forward to (default: the system's)
  HXU_LINK_PIPE          the pipe name (default \\.\pipe\hx-unbound-floor-link)
  HXU_PROXY_LOG          the log file (default %TEMP%\hx-unbound-winusb-proxy.log)
  HXU_PROXY_LOG_FRAMES   1: log every frame header; 2: also each stream frame's window edge and its first 64 bytes (hex)
  HXU_BRIDGE_OFF         1: forward only, no bridge
*/
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <sddl.h>
#include <stdarg.h>
#include <share.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#pragma comment(lib, "advapi32.lib")

typedef ULONG(WINAPI *NtToWin_t)(LONG);

static DWORD win32_of(LONG status)
{
    static NtToWin_t f;
    if (status == (LONG)0xC0000120L)
        return ERROR_OPERATION_ABORTED;
    if ((status & 0xFFFF0000L) == (LONG)0xC0070000L)
        return (DWORD)(status & 0xFFFF);
    if (!f)
        f = (NtToWin_t)GetProcAddress(GetModuleHandleW(L"ntdll.dll"), "RtlNtStatusToDosError");
    return f ? f(status) : ERROR_GEN_FAILURE;
}

typedef PVOID IFACE;
#define EP_OUT 0x01
#define EP_IN 0x81
#define RANGE_LO 0x10F0
#define RANGE_HI 0x10F3
#define NSTREAMS (RANGE_HI - RANGE_LO + 1)
#define ST_SUCCESS 0x00000000L
#define ST_PENDING 0x00000103L
#define ST_CANCELLED ((LONG)0xC0000120L)
#define ST_IO_TIMEOUT ((LONG)0xC00000B5L)
#define NT_FROM_WIN32(e) ((LONG)(0xC0070000L | ((e) & 0xFFFF)))
#define MAX_QUEUE (4u << 20)            /* HX Edit-bound bytes held before the proxy stops reading ahead */
#define MAX_FRAME (8 + 0xFFFF + 3)
#define CLIENT_WRITE_MS 5000
#define PIPE_WRITE_MS 2000

/* ---------------------------------------------------------------------------------------------------- the log */

static CRITICAL_SECTION g_logcs;
static FILE *g_log;
static int g_log_frames;
static INIT_ONCE g_once = INIT_ONCE_STATIC_INIT;

static void plog(const char *fmt, ...)
{
    SYSTEMTIME t;
    va_list a;
    if (!g_log)
        return;
    GetLocalTime(&t);
    EnterCriticalSection(&g_logcs);
    fprintf(g_log, "%02u:%02u:%02u.%03u [%lu] ", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds, GetCurrentThreadId());
    va_start(a, fmt);
    vfprintf(g_log, fmt, a);
    va_end(a);
    fputc('\n', g_log);
    fflush(g_log);
    LeaveCriticalSection(&g_logcs);
}

#define LOG_BYTES 64

static void log_frame(const char *what, const UCHAR *p, ULONG n)
{
    ULONG w0, w1, s0 = 0, s1 = 0, i, m;
    int type, at;
    char hex[2 * LOG_BYTES + 1];
    if (!g_log_frames || n < 8)
        return;
    memcpy(&w0, p, 4);
    memcpy(&w1, p + 4, 4);
    type = (int)(w0 >> 28);
    at = type == 2 ? 12 : 8;
    if (n >= (ULONG)at + 4)
        memcpy(&s0, p + at, 4);
    if (g_log_frames < 2) {
        plog("%s src %04lx dst %04lx type %d len %lu flags %02lx seq %lu (%lu bytes)", what, w1 & 0xFFFF, w1 >> 16, type,
             w0 & 0xFFFF, s0 >> 24, (s0 >> 8) & 0xFF, n);
        return;
    }
    /* (2: the stream header's window edge, then the frame from its start, padding included, up to LOG_BYTES: enough
       for a whole small reply, the size that went missing in session A's step 5) */
    if (n >= (ULONG)at + 8)
        memcpy(&s1, p + at + 4, 4);
    m = n < LOG_BYTES ? n : LOG_BYTES;
    for (i = 0; i < m; i++)
        sprintf_s(hex + 2 * i, 3, "%02x", p[i]);
    hex[2 * m] = 0;
    plog("%s src %04lx dst %04lx type %d len %lu flags %02lx seq %lu win %08lx (%lu bytes) %s%s", what, w1 & 0xFFFF,
         w1 >> 16, type, w0 & 0xFFFF, s0 >> 24, (s0 >> 8) & 0xFF, s1, n, hex, n > m ? ".." : "");
}

/* ---------------------------------------------------------------------------------------------------- the real WinUSB */

#define WINUSB_ALL(X) \
    X(0, WinUsb_AbortPipe) X(1, WinUsb_AbortPipeAsync) X(2, WinUsb_ControlTransfer) X(3, WinUsb_FlushPipe) \
    X(4, WinUsb_Free) X(5, WinUsb_GetAdjustedFrameNumber) X(6, WinUsb_GetAssociatedInterface) \
    X(7, WinUsb_GetCurrentAlternateSetting) X(8, WinUsb_GetCurrentFrameNumber) X(9, WinUsb_GetCurrentFrameNumberAndQpc) \
    X(10, WinUsb_GetDescriptor) X(11, WinUsb_GetOverlappedResult) X(12, WinUsb_GetPipePolicy) \
    X(13, WinUsb_GetPowerPolicy) X(14, WinUsb_Initialize) X(15, WinUsb_ParseConfigurationDescriptor) \
    X(16, WinUsb_ParseDescriptors) X(17, WinUsb_QueryDeviceInformation) X(18, WinUsb_QueryInterfaceSettings) \
    X(19, WinUsb_QueryPipe) X(20, WinUsb_QueryPipeEx) X(21, WinUsb_ReadIsochPipe) X(22, WinUsb_ReadIsochPipeAsap) \
    X(23, WinUsb_ReadPipe) X(24, WinUsb_RegisterIsochBuffer) X(25, WinUsb_ResetPipe) X(26, WinUsb_ResetPipeAsync) \
    X(27, WinUsb_SetCurrentAlternateSetting) X(28, WinUsb_SetCurrentAlternateSettingAsync) X(29, WinUsb_SetPipePolicy) \
    X(30, WinUsb_SetPowerPolicy) X(31, WinUsb_StartTrackingForTimeSync) X(32, WinUsb_StopTrackingForTimeSync) \
    X(33, WinUsb_UnregisterIsochBuffer) X(34, WinUsb_WriteIsochPipe) X(35, WinUsb_WriteIsochPipeAsap) \
    X(36, WinUsb_WritePipe)
#define NREAL 37

#define NAME_OF(i, n) #n,
static const char *const g_names[NREAL] = {WINUSB_ALL(NAME_OF)};
FARPROC g_real[NREAL];          /* (not static: the forwarders jump through it) */
static HMODULE g_real_dll;
static HMODULE g_self;

typedef BOOL(WINAPI *Init_t)(HANDLE, IFACE *);
typedef BOOL(WINAPI *Free_t)(IFACE);
typedef BOOL(WINAPI *Pipe_t)(IFACE, UCHAR);
typedef BOOL(WINAPI *Xfer_t)(IFACE, UCHAR, PUCHAR, ULONG, PULONG, LPOVERLAPPED);
typedef BOOL(WINAPI *Ovl_t)(IFACE, LPOVERLAPPED, LPDWORD, BOOL);
typedef BOOL(WINAPI *SetPol_t)(IFACE, UCHAR, ULONG, ULONG, PVOID);
typedef BOOL(WINAPI *Desc_t)(IFACE, UCHAR, UCHAR, USHORT, PUCHAR, ULONG, PULONG);
#define REAL(i, t) ((t)g_real[i])

static void missing_real(void)
{
    plog("a WinUSB function was called that the real WinUSB doesn't have; stopping the process");
    TerminateProcess(GetCurrentProcess(), 3);
}

static BOOL CALLBACK load_real(PINIT_ONCE once, PVOID p, PVOID *ctx)
{
    WCHAR path[MAX_PATH + 32], logpath[MAX_PATH + 64];
    char frames[8];
    DWORD n;
    int i;
    HMODULE self_pin = NULL;
    BOOL pinned;
    (void)once; (void)p; (void)ctx;
    InitializeCriticalSection(&g_logcs);
    n = GetEnvironmentVariableW(L"HXU_PROXY_LOG", logpath, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) {
        n = GetTempPathW(MAX_PATH, logpath);
        if (n && n < MAX_PATH)
            wcscat_s(logpath, MAX_PATH + 64, L"hx-unbound-winusb-proxy.log");
        else
            logpath[0] = 0;
    }
    if (logpath[0])
        g_log = _wfsopen(logpath, L"a", _SH_DENYNO);
    n = GetEnvironmentVariableA("HXU_PROXY_LOG_FRAMES", frames, sizeof frames);
    g_log_frames = n > 0 && n < sizeof frames && (frames[0] == '1' || frames[0] == '2') ? frames[0] - '0' : 0;

    n = GetEnvironmentVariableW(L"HXU_REAL_WINUSB", path, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) {
        n = GetSystemWow64DirectoryW(path, MAX_PATH);           /* 0 on 32-bit Windows */
        if (n == 0 || n >= MAX_PATH)
            n = GetSystemDirectoryW(path, MAX_PATH);
        wcscat_s(path, MAX_PATH + 32, L"\\winusb.dll");
    }
    g_real_dll = LoadLibraryExW(path, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (g_real_dll == g_self)
        g_real_dll = NULL;
    /* Stay loaded for the life of the process. libusb frees WinUSB after a session (HX Edit probes the Floor, then opens
       it again) and loads it again by the bare name. The real winusb.dll loaded above has the same module name and stays
       in the process, so that second load would find it, not this proxy (live step 2, 2026-12-07). Pinned, the proxy
       is the loaded "winusb.dll" every later load finds first. (Done here, on the first call, not in DllMain.) */
    pinned = GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                                (LPCWSTR)(void *)&load_real, &self_pin);
    plog("proxy %p loaded in process %lu; real WinUSB %ls: %s; %s", (void *)g_self, GetCurrentProcessId(), path,
         g_real_dll ? "loaded" : "NOT loaded", pinned ? "pinned" : "NOT pinned");
    for (i = 0; i < NREAL; i++) {
        g_real[i] = g_real_dll ? GetProcAddress(g_real_dll, g_names[i]) : NULL;
        if (!g_real[i])
            g_real[i] = (FARPROC)missing_real;
    }
    return TRUE;
}

void ensure_real(void) { InitOnceExecuteOnce(&g_once, load_real, NULL, NULL); }

/* The functions the proxy doesn't wrap go straight to the real ones: the registers and the stack are as the caller
   left them, so any signature works. */
#define FWD(i, n) \
    __declspec(naked) void fwd_##n(void) { __asm pushad __asm call ensure_real __asm popad __asm jmp dword ptr [g_real + 4 * i] }
FWD(1, WinUsb_AbortPipeAsync)
FWD(2, WinUsb_ControlTransfer)
FWD(5, WinUsb_GetAdjustedFrameNumber)
FWD(6, WinUsb_GetAssociatedInterface)
FWD(7, WinUsb_GetCurrentAlternateSetting)
FWD(8, WinUsb_GetCurrentFrameNumber)
FWD(9, WinUsb_GetCurrentFrameNumberAndQpc)
FWD(10, WinUsb_GetDescriptor)
FWD(12, WinUsb_GetPipePolicy)
FWD(13, WinUsb_GetPowerPolicy)
FWD(15, WinUsb_ParseConfigurationDescriptor)
FWD(16, WinUsb_ParseDescriptors)
FWD(17, WinUsb_QueryDeviceInformation)
FWD(18, WinUsb_QueryInterfaceSettings)
FWD(19, WinUsb_QueryPipe)
FWD(20, WinUsb_QueryPipeEx)
FWD(21, WinUsb_ReadIsochPipe)
FWD(22, WinUsb_ReadIsochPipeAsap)
FWD(24, WinUsb_RegisterIsochBuffer)
FWD(26, WinUsb_ResetPipeAsync)
FWD(27, WinUsb_SetCurrentAlternateSetting)
FWD(28, WinUsb_SetCurrentAlternateSettingAsync)
FWD(30, WinUsb_SetPowerPolicy)
FWD(31, WinUsb_StartTrackingForTimeSync)
FWD(32, WinUsb_StopTrackingForTimeSync)
FWD(33, WinUsb_UnregisterIsochBuffer)
FWD(34, WinUsb_WriteIsochPipe)
FWD(35, WinUsb_WriteIsochPipeAsap)

/* ---------------------------------------------------------------------------------------------------- frames */

typedef struct {
    ULONG off, end;             /* the frame's padded extent in the transfer */
    USHORT src, dst;
} Seg;

static int in_range(ULONG a) { return a >= RANGE_LO && a <= RANGE_HI; }

static int all_zero(const UCHAR *p, ULONG n)
{
    while (n--)
        if (*p++)
            return 0;
    return 1;
}

/* Split one transfer into frames. Returns the count, or -1 when it doesn't parse. Zero bytes after the last frame
   count as its padding. */
static int split(const UCHAR *p, ULONG n, Seg *segs, int max)
{
    ULONG off = 0, w0, w1, ln, ext;
    int k = 0, type, ver;
    while (off < n) {
        if (n - off < 8) {
            if (k && all_zero(p + off, n - off)) { segs[k - 1].end = n; return k; }
            return -1;
        }
        memcpy(&w0, p + off, 4);
        memcpy(&w1, p + off + 4, 4);
        type = (int)(w0 >> 28);
        ver = (int)((w0 >> 26) & 3);
        ln = w0 & 0xFFFF;
        if ((type != 1 && type != 2) || ver != 2 || off + 8 + ln > n) {
            if (k && all_zero(p + off, n - off)) { segs[k - 1].end = n; return k; }
            return -1;
        }
        if (k == max)
            return -1;
        ext = (8 + ln + 3) & ~3u;
        segs[k].off = off;
        segs[k].end = off + ext < n ? off + ext : n;
        segs[k].src = (USHORT)(w1 & 0xFFFF);
        segs[k].dst = (USHORT)(w1 >> 16);
        off = segs[k].end;
        k++;
    }
    return k;
}

/* How many bytes of p[0..n) are whole frames that fit in max (0 when the first frame doesn't fit). */
static ULONG fit_frames(const UCHAR *p, ULONG n, ULONG max)
{
    ULONG off = 0, w0, ext;
    while (off + 8 <= n) {
        memcpy(&w0, p + off, 4);
        ext = (8 + (w0 & 0xFFFF) + 3) & ~3u;
        if (off + ext > max)
            break;
        off += ext;
    }
    return off;
}

/* ---------------------------------------------------------------------------------------------------- the bridge */

typedef struct HxRead {
    struct HxRead *next;
    PUCHAR buf;
    ULONG len;
    LPOVERLAPPED ov;            /* NULL: a synchronous read, done* below */
    HANDLE done;
    ULONG done_len;
    LONG done_status;
} HxRead;

typedef struct Chunk {          /* bytes waiting for HX Edit, or a frame waiting for the client */
    struct Chunk *next;
    ULONG len, off;
    UCHAR data[1];
} Chunk;

typedef struct {
    int open;
    USHORT remote;
    UCHAR seq;                  /* the client's last stream sequence number */
    ULONG window;               /* its last receive-window edge */
} Stream;

typedef struct {
    IFACE h;
    HANDLE file;
    CRITICAL_SECTION cs;
    HxRead *rhead, *rtail;
    Chunk *bhead, *btail;       /* for HX Edit */
    ULONG qbytes;
    LONG sticky;                /* a failed real read's status, given to every later HX Edit read */
    ULONG read_len;             /* HX Edit's read size: the proxy reads with the same, so transfers group as they would */
    HANDLE kick, stop, close_ev, out_kick;
    HANDLE reader, piper;
    int closed;                 /* no client from now on */
    int client;
    Chunk *fhead, *ftail;       /* for the client */
    ULONG fbytes;
    CRITICAL_SECTION wcs;       /* one client frame on the wire at a time */
    Stream streams[NSTREAMS];
    ULONG n_in, n_hx, n_client, n_dropped;
} Bridge;

static Bridge *g_bridge;

static Bridge *bridged(IFACE h) { return g_bridge && g_bridge->h == h ? g_bridge : NULL; }

static void complete_read(HxRead *r, LONG status, ULONG n)
{
    if (r->ov) {
        r->ov->InternalHigh = n;
        MemoryBarrier();
        r->ov->Internal = (ULONG_PTR)status;
        if (r->ov->hEvent)
            SetEvent((HANDLE)((ULONG_PTR)r->ov->hEvent & ~(ULONG_PTR)1));
        free(r);
    } else {
        r->done_len = n;
        r->done_status = status;
        SetEvent(r->done);
    }
}

/* under cs */
static void satisfy(Bridge *b)
{
    while (b->rhead) {
        HxRead *r = b->rhead;
        Chunk *c = b->bhead;
        ULONG left, n;
        if (!c) {
            if (!b->sticky)
                return;
            b->rhead = r->next;
            if (!b->rhead)
                b->rtail = NULL;
            complete_read(r, b->sticky, 0);
            continue;
        }
        left = c->len - c->off;
        n = left <= r->len ? left : fit_frames(c->data + c->off, left, r->len);
        if (n == 0)
            n = r->len;         /* a frame bigger than HX Edit's buffer: what fits, the rest next time */
        memcpy(r->buf, c->data + c->off, n);
        c->off += n;
        b->rhead = r->next;
        if (!b->rhead)
            b->rtail = NULL;
        if (c->off == c->len) {
            b->bhead = c->next;
            if (!b->bhead)
                b->btail = NULL;
            b->qbytes -= c->len;
            free(c);
            SetEvent(b->kick);
        }
        complete_read(r, ST_SUCCESS, n);
    }
}

static void cancel_reads(Bridge *b, LONG status)
{
    EnterCriticalSection(&b->cs);
    while (b->rhead) {
        HxRead *r = b->rhead;
        b->rhead = r->next;
        complete_read(r, status, 0);
    }
    b->rtail = NULL;
    LeaveCriticalSection(&b->cs);
}

static Chunk *chunk(const UCHAR *p, ULONG n)
{
    Chunk *c = (Chunk *)malloc(sizeof(Chunk) + n);
    if (!c)
        return NULL;
    c->next = NULL;
    c->len = n;
    c->off = 0;
    memcpy(c->data, p, n);
    return c;
}

/* under cs */
static void push_hx(Bridge *b, Chunk *c)
{
    if (!c)
        return;
    if (b->btail)
        b->btail->next = c;
    else
        b->bhead = c;
    b->btail = c;
    b->qbytes += c->len;
    b->n_hx++;
}

static void fail_closed(Bridge *b, const char *why)
{
    EnterCriticalSection(&b->cs);
    if (!b->closed) {
        b->closed = 1;
        plog("bridge closed: %s", why);
        SetEvent(b->close_ev);
    }
    LeaveCriticalSection(&b->cs);
}

/* One completed real IN transfer. */
static void route(Bridge *b, const UCHAR *p, ULONG n)
{
    int max = (int)(n / 8 + 1), k, i, ours = 0;         /* (the smallest frame is its 8-byte header) */
    Seg *segs = (Seg *)malloc(max * sizeof(Seg));
    if (!segs)
        return;
    k = split(p, n, segs, max);
    EnterCriticalSection(&b->cs);
    b->n_in++;
    if (k < 0) {
        LeaveCriticalSection(&b->cs);
        plog("IN transfer of %lu bytes doesn't parse: passed to HX Edit unchanged", n);
        fail_closed(b, "an IN transfer that doesn't parse");
        EnterCriticalSection(&b->cs);
        push_hx(b, chunk(p, n));
        satisfy(b);
        LeaveCriticalSection(&b->cs);
        free(segs);
        return;
    }
    for (i = 0; i < k; i++) {
        log_frame(in_range(segs[i].dst) ? "IN  -> bridge" : "IN  -> HX Edit", p + segs[i].off, segs[i].end - segs[i].off);
        ours += in_range(segs[i].dst);
    }
    if (!ours) {
        push_hx(b, chunk(p, n));                /* the usual case: the transfer as it came */
    } else {
        UCHAR *keep = (UCHAR *)malloc(n);
        ULONG kn = 0;
        for (i = 0; i < k; i++) {
            const UCHAR *f = p + segs[i].off;
            ULONG fl = segs[i].end - segs[i].off;
            if (!in_range(segs[i].dst)) {
                if (keep)
                    memcpy(keep + kn, f, fl);
                kn += fl;
                continue;
            }
            {
                ULONG s0 = 0;
                int at = (f[3] >> 4) == 2 ? 12 : 8;
                Stream *s = &b->streams[segs[i].dst - RANGE_LO];
                if (fl >= (ULONG)at + 4)
                    memcpy(&s0, f + at, 4);
                if ((s0 >> 24) & 0x02)
                    s->open = 0;                /* the Floor closed that stream */
            }
            if (b->client && !b->closed && b->fbytes < MAX_QUEUE) {
                Chunk *c = chunk(f, fl);
                if (c) {
                    if (b->ftail)
                        b->ftail->next = c;
                    else
                        b->fhead = c;
                    b->ftail = c;
                    b->fbytes += fl;
                    b->n_client++;
                    SetEvent(b->out_kick);
                }
            } else {
                b->n_dropped++;
            }
        }
        if (kn && keep)
            push_hx(b, chunk(keep, kn));
        free(keep);
    }
    satisfy(b);
    LeaveCriticalSection(&b->cs);
    free(segs);
}

typedef struct {
    OVERLAPPED ov;
    UCHAR *buf;
    ULONG cap;
} RealRead;

static DWORD WINAPI reader_main(LPVOID arg)
{
    Bridge *b = (Bridge *)arg;
    RealRead rr[2];
    int head = 0, count = 0, i;
    memset(rr, 0, sizeof rr);
    for (i = 0; i < 2; i++)
        rr[i].ov.hEvent = CreateEventW(NULL, TRUE, FALSE, NULL);
    for (;;) {
        HANDLE w[3];
        DWORD r, got = 0;
        ULONG len;
        int can;
        EnterCriticalSection(&b->cs);
        len = b->read_len;
        can = len && !b->sticky && b->qbytes < MAX_QUEUE;
        LeaveCriticalSection(&b->cs);
        while (can && count < 2) {
            RealRead *q = &rr[(head + count) % 2];
            HANDLE ev = q->ov.hEvent;
            if (q->cap < len) {
                free(q->buf);
                q->buf = (UCHAR *)malloc(len);
                q->cap = q->buf ? len : 0;
                if (!q->buf)
                    break;
            }
            memset(&q->ov, 0, sizeof q->ov);
            q->ov.hEvent = ev;
            if (!REAL(23, Xfer_t)(b->h, EP_IN, q->buf, len, NULL, &q->ov) && GetLastError() != ERROR_IO_PENDING) {
                DWORD e = GetLastError();
                plog("real IN read failed at once: error %lu", e);
                EnterCriticalSection(&b->cs);
                b->sticky = NT_FROM_WIN32(e);
                satisfy(b);
                LeaveCriticalSection(&b->cs);
                break;
            }
            count++;
        }
        w[0] = b->stop;
        w[1] = b->kick;
        w[2] = count ? rr[head].ov.hEvent : NULL;
        r = WaitForMultipleObjects(count ? 3 : 2, w, FALSE, INFINITE);
        if (r == WAIT_OBJECT_0)
            break;
        if (r == WAIT_OBJECT_0 + 1)
            continue;
        {
            RealRead *q = &rr[head];
            BOOL ok = REAL(11, Ovl_t)(b->h, &q->ov, &got, FALSE);
            LONG st = (LONG)q->ov.Internal;
            head = (head + 1) % 2;
            count--;
            if (ok) {
                route(b, q->buf, got);
            } else if (st == ST_IO_TIMEOUT) {
                EnterCriticalSection(&b->cs);           /* as stock: HX Edit's oldest read times out */
                if (b->rhead) {
                    HxRead *x = b->rhead;
                    b->rhead = x->next;
                    if (!b->rhead)
                        b->rtail = NULL;
                    complete_read(x, st, 0);
                }
                LeaveCriticalSection(&b->cs);
            } else {
                plog("real IN read failed: status %08lx", (ULONG)st);
                EnterCriticalSection(&b->cs);
                b->sticky = st ? st : NT_FROM_WIN32(GetLastError());
                satisfy(b);
                LeaveCriticalSection(&b->cs);
            }
        }
    }
    if (count) {
        REAL(0, Pipe_t)(b->h, EP_IN);                   /* only the proxy's own reads are left on that pipe */
        for (i = 0; i < count; i++) {
            DWORD got;
            REAL(11, Ovl_t)(b->h, &rr[(head + i) % 2].ov, &got, TRUE);
        }
    }
    for (i = 0; i < 2; i++) {
        CloseHandle(rr[i].ov.hEvent);
        free(rr[i].buf);
    }
    return 0;
}

/* ---------------------------------------------------------------------------------------------------- the client */

static BOOL client_write(Bridge *b, const UCHAR *p, ULONG n)
{
    OVERLAPPED ov;
    DWORD got = 0;
    BOOL ok;
    memset(&ov, 0, sizeof ov);
    ov.hEvent = CreateEventW(NULL, TRUE, FALSE, NULL);
    EnterCriticalSection(&b->wcs);
    log_frame("OUT <- bridge", p, n);
    ok = REAL(36, Xfer_t)(b->h, EP_OUT, (PUCHAR)p, n, NULL, &ov);
    if (!ok && GetLastError() == ERROR_IO_PENDING) {
        if (WaitForSingleObject(ov.hEvent, CLIENT_WRITE_MS) != WAIT_OBJECT_0) {
            plog("a bridge frame took over %d ms to go out: cancelling it", CLIENT_WRITE_MS);
            CancelIoEx(b->file, &ov);
            WaitForSingleObject(ov.hEvent, 1000);
        }
        ok = REAL(11, Ovl_t)(b->h, &ov, &got, FALSE) && got == n;
    }
    LeaveCriticalSection(&b->wcs);
    CloseHandle(ov.hEvent);
    return ok;
}

/* A FIN on every stream the client left open, so the Floor doesn't keep a half-open stream. */
static void send_fins(Bridge *b)
{
    int i;
    for (i = 0; i < NSTREAMS; i++) {
        ULONG f[4];
        int open;
        EnterCriticalSection(&b->cs);
        open = b->streams[i].open;
        if (open) {
            Stream *s = &b->streams[i];
            f[0] = (1u << 28) | (2u << 26) | 8u;
            f[1] = (ULONG)(RANGE_LO + i) | ((ULONG)s->remote << 16);
            f[2] = (0x02u << 24) | ((ULONG)(UCHAR)(s->seq + 1) << 8);
            f[3] = s->window;
            s->open = 0;
        }
        LeaveCriticalSection(&b->cs);
        if (open) {
            plog("FIN for bridge stream %04lx -> %04lx", f[1] & 0xFFFF, f[1] >> 16);
            client_write(b, (const UCHAR *)f, sizeof f);
        }
    }
}

/* A frame from the client: checked, then sent. FALSE drops the client. */
static BOOL from_client(Bridge *b, const UCHAR *p, ULONG n)
{
    ULONG w0, w1, s0, s1, ln, src;
    int type, at;
    Stream *s;
    if (n < 16)
        return FALSE;
    memcpy(&w0, p, 4);
    memcpy(&w1, p + 4, 4);
    type = (int)(w0 >> 28);
    ln = w0 & 0xFFFF;
    src = w1 & 0xFFFF;
    at = type == 2 ? 12 : 8;
    if ((type != 1 && type != 2) || ((w0 >> 26) & 3) != 2 || (n != 8 + ln && n != ((8 + ln + 3) & ~3u)) ||
        !in_range(src) || n < (ULONG)at + 8) {
        plog("refused a client frame (type %d, len %lu of %lu bytes, src %04lx)", type, ln, n, src);
        return FALSE;
    }
    memcpy(&s0, p + at, 4);
    memcpy(&s1, p + at + 4, 4);
    EnterCriticalSection(&b->cs);
    s = &b->streams[src - RANGE_LO];
    if ((s0 >> 24) & 0x01) {
        s->open = 1;
        s->remote = (USHORT)(w1 >> 16);
    }
    s->seq = (UCHAR)((s0 >> 8) & 0xFF);
    s->window = s1;
    if ((s0 >> 24) & 0x02)
        s->open = 0;
    LeaveCriticalSection(&b->cs);
    return client_write(b, p, n);
}

static HANDLE make_pipe(void)
{
    WCHAR name[256];
    HANDLE tok, pipe = INVALID_HANDLE_VALUE;
    SECURITY_ATTRIBUTES sa = {sizeof sa, NULL, FALSE};
    union { TOKEN_USER u; UCHAR raw[256]; } tu;
    DWORD n;
    LPWSTR sid = NULL;
    WCHAR sddl[256];
    if (!GetEnvironmentVariableW(L"HXU_LINK_PIPE", name, 256) || name[0] == 0)
        wcscpy_s(name, 256, L"\\\\.\\pipe\\hx-unbound-floor-link");
    if (OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &tok)) {
        if (GetTokenInformation(tok, TokenUser, &tu, sizeof tu, &n) && ConvertSidToStringSidW(tu.u.User.Sid, &sid)) {
            swprintf_s(sddl, 256, L"D:P(A;;GA;;;%s)", sid);       /* this user only */
            ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, SDDL_REVISION_1, &sa.lpSecurityDescriptor, NULL);
            LocalFree(sid);
        }
        CloseHandle(tok);
    }
    if (sa.lpSecurityDescriptor) {
        pipe = CreateNamedPipeW(name, PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
                                PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS, 1,
                                1 << 16, 1 << 16, 0, &sa);
        LocalFree(sa.lpSecurityDescriptor);
    }
    plog("pipe %ls: %s (error %lu)", name, pipe == INVALID_HANDLE_VALUE ? "not made" : "open", GetLastError());
    return pipe;
}

static BOOL pipe_write(Bridge *b, HANDLE pipe, const UCHAR *p, ULONG n)
{
    OVERLAPPED ov;
    DWORD got = 0;
    BOOL ok;
    HANDLE w[2];
    memset(&ov, 0, sizeof ov);
    ov.hEvent = CreateEventW(NULL, TRUE, FALSE, NULL);
    ok = WriteFile(pipe, p, n, NULL, &ov);
    if (!ok && GetLastError() == ERROR_IO_PENDING) {
        w[0] = ov.hEvent;
        w[1] = b->stop;
        if (WaitForMultipleObjects(2, w, FALSE, PIPE_WRITE_MS) != WAIT_OBJECT_0) {
            CancelIoEx(pipe, &ov);
            GetOverlappedResult(pipe, &ov, &got, TRUE);
            CloseHandle(ov.hEvent);
            return FALSE;
        }
        ok = GetOverlappedResult(pipe, &ov, &got, FALSE);
    } else if (ok) {
        GetOverlappedResult(pipe, &ov, &got, FALSE);
    }
    CloseHandle(ov.hEvent);
    return ok && got == n;
}

static DWORD WINAPI pipe_main(LPVOID arg)
{
    Bridge *b = (Bridge *)arg;
    HANDLE pipe = make_pipe();
    HANDLE cev = CreateEventW(NULL, TRUE, FALSE, NULL), rev = CreateEventW(NULL, TRUE, FALSE, NULL);
    UCHAR *buf = (UCHAR *)malloc(MAX_FRAME);
    int done = pipe == INVALID_HANDLE_VALUE || !buf;
    while (!done) {
        OVERLAPPED co;
        HANDLE w[4];
        DWORD r, got;
        memset(&co, 0, sizeof co);
        co.hEvent = cev;
        if (!ConnectNamedPipe(pipe, &co)) {
            DWORD e = GetLastError();
            if (e == ERROR_IO_PENDING) {
                w[0] = cev; w[1] = b->stop; w[2] = b->close_ev;
                r = WaitForMultipleObjects(3, w, FALSE, INFINITE);
                if (r != WAIT_OBJECT_0) {
                    CancelIoEx(pipe, &co);
                    GetOverlappedResult(pipe, &co, &got, TRUE);
                    break;
                }
                if (!GetOverlappedResult(pipe, &co, &got, FALSE)) {
                    DisconnectNamedPipe(pipe);
                    continue;
                }
            } else if (e != ERROR_PIPE_CONNECTED) {
                plog("pipe connect failed: error %lu", e);
                break;
            }
        }
        EnterCriticalSection(&b->cs);
        b->client = !b->closed;
        LeaveCriticalSection(&b->cs);
        if (!b->client) {
            DisconnectNamedPipe(pipe);
            break;
        }
        plog("client connected");
        for (;;) {                              /* one client session */
            OVERLAPPED ro;
            int end = 0;
            memset(&ro, 0, sizeof ro);
            ro.hEvent = rev;
            if (!ReadFile(pipe, buf, MAX_FRAME, NULL, &ro) && GetLastError() != ERROR_IO_PENDING) {
                plog("client read ended: error %lu", GetLastError());
                break;
            }
            while (!end) {
                w[0] = rev; w[1] = b->out_kick; w[2] = b->stop; w[3] = b->close_ev;
                r = WaitForMultipleObjects(4, w, FALSE, INFINITE);
                if (r == WAIT_OBJECT_0) {
                    if (!GetOverlappedResult(pipe, &ro, &got, FALSE)) {
                        plog("client read ended: error %lu", GetLastError());
                        end = 2;
                    } else if (!from_client(b, buf, got)) {
                        end = 2;
                    } else {
                        end = 1;                /* read the next frame */
                    }
                } else if (r == WAIT_OBJECT_0 + 1) {
                    ResetEvent(b->out_kick);
                    for (;;) {
                        Chunk *c;
                        EnterCriticalSection(&b->cs);
                        c = b->fhead;
                        if (c) {
                            b->fhead = c->next;
                            if (!b->fhead)
                                b->ftail = NULL;
                            b->fbytes -= c->len;
                        }
                        LeaveCriticalSection(&b->cs);
                        if (!c)
                            break;
                        if (!pipe_write(b, pipe, c->data, c->len)) {
                            plog("writing to the client failed or stalled: dropping it");
                            end = 2;
                        }
                        free(c);
                        if (end)
                            break;
                    }
                } else {
                    end = 2;
                }
            }
            if (end == 2) {
                CancelIoEx(pipe, &ro);
                GetOverlappedResult(pipe, &ro, &got, TRUE);
                break;
            }
        }
        EnterCriticalSection(&b->cs);
        b->client = 0;
        while (b->fhead) {
            Chunk *c = b->fhead;
            b->fhead = c->next;
            free(c);
        }
        b->ftail = NULL;
        b->fbytes = 0;
        LeaveCriticalSection(&b->cs);
        FlushFileBuffers(pipe);
        DisconnectNamedPipe(pipe);
        send_fins(b);
        plog("client gone");
        if (WaitForSingleObject(b->stop, 0) == WAIT_OBJECT_0 || WaitForSingleObject(b->close_ev, 0) == WAIT_OBJECT_0)
            break;
    }
    send_fins(b);
    if (pipe != INVALID_HANDLE_VALUE)
        CloseHandle(pipe);
    CloseHandle(cev);
    CloseHandle(rev);
    free(buf);
    plog("pipe closed");
    return 0;
}

/* ---------------------------------------------------------------------------------------------------- start, stop */

static void bridge_start(IFACE h, HANDLE file)
{
    Bridge *b = (Bridge *)calloc(1, sizeof(Bridge));
    if (!b)
        return;
    b->h = h;
    b->file = file;
    InitializeCriticalSection(&b->cs);
    InitializeCriticalSection(&b->wcs);
    b->kick = CreateEventW(NULL, FALSE, FALSE, NULL);
    b->stop = CreateEventW(NULL, TRUE, FALSE, NULL);
    b->close_ev = CreateEventW(NULL, TRUE, FALSE, NULL);
    b->out_kick = CreateEventW(NULL, TRUE, FALSE, NULL);
    g_bridge = b;
    b->reader = CreateThread(NULL, 0, reader_main, b, 0, NULL);
    b->piper = CreateThread(NULL, 0, pipe_main, b, 0, NULL);
    plog("bridge started on interface %p", h);
}

static void bridge_stop(Bridge *b)
{
    SetEvent(b->stop);
    if (b->piper) {
        WaitForSingleObject(b->piper, 10000);
        CloseHandle(b->piper);
    }
    if (b->reader) {
        WaitForSingleObject(b->reader, 10000);
        CloseHandle(b->reader);
    }
    cancel_reads(b, ST_CANCELLED);
    plog("bridge stopped: %lu IN transfers, %lu to HX Edit, %lu frames to the client, %lu dropped", b->n_in, b->n_hx,
         b->n_client, b->n_dropped);
    g_bridge = NULL;
    while (b->bhead) {
        Chunk *c = b->bhead;
        b->bhead = c->next;
        free(c);
    }
    CloseHandle(b->kick);
    CloseHandle(b->stop);
    CloseHandle(b->close_ev);
    CloseHandle(b->out_kick);
    DeleteCriticalSection(&b->cs);
    DeleteCriticalSection(&b->wcs);
    free(b);
}

static int want_bridge(void)
{
    char v[8];
    DWORD n = GetEnvironmentVariableA("HXU_BRIDGE_OFF", v, sizeof v);
    return !(n > 0 && n < sizeof v && v[0] == '1');
}

/* ---------------------------------------------------------------------------------------------------- the wrapped functions */

BOOL WINAPI WinUsb_Initialize(HANDLE file, IFACE *out)
{
    BOOL ok;
    ensure_real();
    ok = REAL(14, Init_t)(file, out);
    if (ok && out && *out && !g_bridge && want_bridge()) {
        UCHAR d[18];
        ULONG n = 0;
        if (REAL(10, Desc_t)(*out, 1, 0, 0, d, sizeof d, &n) && n >= 12) {
            USHORT vid = (USHORT)(d[8] | d[9] << 8), pid = (USHORT)(d[10] | d[11] << 8);
            plog("WinUsb_Initialize: device %04x:%04x", vid, pid);
            if (vid == 0x0E41 && (pid == 0x4248 || pid == 0x4249 || pid == 0x424A))
                bridge_start(*out, file);
        }
    }
    return ok;
}

BOOL WINAPI WinUsb_Free(IFACE h)
{
    Bridge *b;
    ensure_real();
    if ((b = bridged(h)) != NULL)
        bridge_stop(b);
    return REAL(4, Free_t)(h);
}

BOOL WINAPI WinUsb_ReadPipe(IFACE h, UCHAR pipe, PUCHAR buf, ULONG len, PULONG got, LPOVERLAPPED ov)
{
    Bridge *b;
    HxRead *r, sync;
    memset(&sync, 0, sizeof sync);
    ensure_real();
    b = bridged(h);
    if (!b || pipe != EP_IN)
        return REAL(23, Xfer_t)(h, pipe, buf, len, got, ov);
    if (got)
        *got = 0;
    if (ov) {
        r = (HxRead *)calloc(1, sizeof *r);
        if (!r) {
            SetLastError(ERROR_NOT_ENOUGH_MEMORY);
            return FALSE;
        }
        ov->InternalHigh = 0;
        ov->Internal = ST_PENDING;
        if (ov->hEvent)
            ResetEvent((HANDLE)((ULONG_PTR)ov->hEvent & ~(ULONG_PTR)1));
        else
            plog("an IN read without an event: its completion can't be seen");
    } else {
        sync.done = CreateEventW(NULL, TRUE, FALSE, NULL);
        r = &sync;
    }
    r->buf = buf;
    r->len = len;
    r->ov = ov;
    EnterCriticalSection(&b->cs);
    if (len > b->read_len) {
        plog("HX Edit reads %lu bytes at a time", len);
        b->read_len = len;
        SetEvent(b->kick);
    }
    if (b->rtail)
        b->rtail->next = r;
    else
        b->rhead = r;
    b->rtail = r;
    satisfy(b);
    LeaveCriticalSection(&b->cs);
    if (ov) {
        SetLastError(ERROR_IO_PENDING);
        return FALSE;
    }
    WaitForSingleObject(sync.done, INFINITE);
    CloseHandle(sync.done);
    if (got)
        *got = sync.done_len;
    if (sync.done_status == ST_SUCCESS)
        return TRUE;
    SetLastError(win32_of(sync.done_status));
    return FALSE;
}

BOOL WINAPI WinUsb_WritePipe(IFACE h, UCHAR pipe, PUCHAR buf, ULONG len, PULONG got, LPOVERLAPPED ov)
{
    Bridge *b;
    ensure_real();
    b = bridged(h);
    if (b && pipe == EP_OUT && buf && len >= 8) {
        ULONG w1;
        memcpy(&w1, buf + 4, 4);
        log_frame("OUT <- HX Edit", buf, len);
        if (in_range(w1 & 0xFFFF))
            fail_closed(b, "HX Edit sent from a bridge address");
    }
    return REAL(36, Xfer_t)(h, pipe, buf, len, got, ov);
}

static BOOL in_pipe_reset(IFACE h, UCHAR pipe, int idx, const char *what)
{
    Bridge *b;
    ensure_real();
    b = bridged(h);
    if (!b || pipe != EP_IN)
        return REAL(idx, Pipe_t)(h, pipe);
    plog("%s on the IN pipe: HX Edit's reads cancelled, the proxy's own go on", what);
    cancel_reads(b, ST_CANCELLED);
    return TRUE;
}

BOOL WINAPI WinUsb_AbortPipe(IFACE h, UCHAR pipe) { return in_pipe_reset(h, pipe, 0, "WinUsb_AbortPipe"); }
BOOL WINAPI WinUsb_ResetPipe(IFACE h, UCHAR pipe) { return in_pipe_reset(h, pipe, 25, "WinUsb_ResetPipe"); }
BOOL WINAPI WinUsb_FlushPipe(IFACE h, UCHAR pipe) { return in_pipe_reset(h, pipe, 3, "WinUsb_FlushPipe"); }

BOOL WINAPI WinUsb_GetOverlappedResult(IFACE h, LPOVERLAPPED ov, LPDWORD got, BOOL wait)
{
    Bridge *b;
    ensure_real();
    b = bridged(h);
    if (!b)
        return REAL(11, Ovl_t)(h, ov, got, wait);
    /* What the real one does (GetOverlappedResult on the device handle): it works the same for an emulated read. */
    return GetOverlappedResult(b->file, ov, got, wait);
}

BOOL WINAPI WinUsb_SetPipePolicy(IFACE h, UCHAR pipe, ULONG type, ULONG len, PVOID value)
{
    ensure_real();
    if (bridged(h))
        plog("WinUsb_SetPipePolicy pipe %02x policy %lu = %lu (%lu bytes)", pipe, type,
             value && len >= 4 ? *(ULONG *)value : (value && len >= 1 ? *(UCHAR *)value : 0), len);
    return REAL(29, SetPol_t)(h, pipe, type, len, value);
}

BOOL WINAPI DllMain(HINSTANCE self, DWORD why, LPVOID r)
{
    (void)r;
    if (why == DLL_PROCESS_ATTACH) {
        g_self = self;
        DisableThreadLibraryCalls(self);
    }
    return TRUE;
}
