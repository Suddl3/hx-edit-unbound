/* harness.c - drives the proxy WinUSB.dll the way HX Edit's libusb 1.0.21 does, for tests/test_link_bridge.py.

It loads the proxy and looks its functions up by name. It keeps K IN reads pending, each with its own event, and waits
for the oldest. It checks completion with HasOverlappedIoCompleted, then GetOverlappedResult, alternating the kernel's
and the proxy's. As the bridge's client it connects to the pipe, sends frames and records what comes back. Arguments
are key=value:

  proxy=PATH out=DIR reads=K readlen=N expect=N (IN transfers to receive) timeout=MS
  pipe=1 expect_pipe=M client=FILE (frames to send once connected) expect_disconnect=1 reconnect=FILE
  hx=FILE (frames HX Edit writes)  abort_at=MS (AbortPipe on the IN pipe that long after the start)
  readlen_small=N (every other read asks for N bytes only)
  until=PATH (keep reads posted until that file exists, within timeout: for a client outside the harness)
  reload=1 (first libusb's probe: load, Initialize, Free, FreeLibrary; then the session loads the DLL again by the same
           name; result.txt names the module that session got)

Out: DIR/hx_in.bin {u32 error, u32 n, data} per completed read; DIR/pipe_in.bin {u32 n, data} per frame, then
{0xFFFFFFFF, u32 error} when the pipe drops; DIR/result.txt key=value lines. Exit 0 when everything expected arrived. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef PVOID IFACE;
typedef BOOL(WINAPI *Init_t)(HANDLE, IFACE *);
typedef BOOL(WINAPI *Free_t)(IFACE);
typedef BOOL(WINAPI *Pipe_t)(IFACE, UCHAR);
typedef BOOL(WINAPI *Xfer_t)(IFACE, UCHAR, PUCHAR, ULONG, PULONG, LPOVERLAPPED);
typedef BOOL(WINAPI *Ovl_t)(IFACE, LPOVERLAPPED, LPDWORD, BOOL);
typedef BOOL(WINAPI *SetPol_t)(IFACE, UCHAR, ULONG, ULONG, PVOID);
typedef BOOL(WINAPI *GetPol_t)(IFACE, UCHAR, ULONG, PULONG, PVOID);
typedef struct { UCHAR RequestType, Request; USHORT Value, Index, Length; } SETUP;
typedef BOOL(WINAPI *Ctl_t)(IFACE, SETUP, PUCHAR, ULONG, PULONG, LPOVERLAPPED);

static Init_t Initialize;
static Free_t Free_;
static Pipe_t AbortPipe;
static Xfer_t ReadPipe, WritePipe;
static Ovl_t GetOvl;
static SetPol_t SetPolicy;
static GetPol_t GetPolicy;
static Ctl_t Control;

static const char *arg(int argc, char **argv, const char *key, const char *dflt)
{
    size_t n = strlen(key);
    int i;
    for (i = 1; i < argc; i++)
        if (!strncmp(argv[i], key, n) && argv[i][n] == '=')
            return argv[i] + n + 1;
    return dflt;
}

static UCHAR *slurp(const char *path, ULONG *len)
{
    FILE *f;
    UCHAR *p;
    *len = 0;
    if (!path || !*path || (f = fopen(path, "rb")) == NULL)
        return NULL;
    fseek(f, 0, SEEK_END);
    *len = (ULONG)ftell(f);
    fseek(f, 0, SEEK_SET);
    p = (UCHAR *)malloc(*len + 1);
    if (fread(p, 1, *len, f) != *len)
        *len = 0;
    fclose(f);
    return p;
}

static IFACE h;
static FILE *hx_in, *pipe_in, *result;
static CRITICAL_SECTION rcs;
static WCHAR pipe_name[256];
static HANDLE pipe = INVALID_HANDLE_VALUE;
static volatile LONG pipe_frames, pipe_dropped;
static HANDLE pipe_thread;

static void say(const char *fmt, ...)
{
    va_list a;
    EnterCriticalSection(&rcs);
    va_start(a, fmt);
    vfprintf(result, fmt, a);
    va_end(a);
    fputc('\n', result);
    fflush(result);
    LeaveCriticalSection(&rcs);
}

static HANDLE open_pipe(DWORD wait_ms)
{
    DWORD start = GetTickCount(), mode = PIPE_READMODE_MESSAGE;
    for (;;) {
        HANDLE p = CreateFileW(pipe_name, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING, FILE_FLAG_OVERLAPPED, NULL);
        if (p != INVALID_HANDLE_VALUE) {
            SetNamedPipeHandleState(p, &mode, NULL, NULL);
            return p;
        }
        if (GetTickCount() - start >= wait_ms)
            return INVALID_HANDLE_VALUE;
        Sleep(20);
    }
}

static BOOL pipe_send(HANDLE p, const UCHAR *data, ULONG n)
{
    OVERLAPPED ov;
    DWORD got = 0;
    BOOL ok;
    memset(&ov, 0, sizeof ov);
    ov.hEvent = CreateEventW(NULL, TRUE, FALSE, NULL);
    ok = WriteFile(p, data, n, NULL, &ov) || GetLastError() == ERROR_IO_PENDING;
    ok = ok && GetOverlappedResult(p, &ov, &got, TRUE) && got == n;
    CloseHandle(ov.hEvent);
    return ok;
}

static void send_records(HANDLE p, const char *path)
{
    ULONG len, off = 0, n;
    UCHAR *recs = slurp(path, &len);
    while (recs && off + 4 <= len) {
        memcpy(&n, recs + off, 4);
        if (!pipe_send(p, recs + off + 4, n))
            say("client_send_failed=%lu", GetLastError());
        off += 4 + n;
    }
    free(recs);
}

static DWORD WINAPI pipe_reader(LPVOID arg)
{
    HANDLE p = (HANDLE)arg;
    UCHAR *buf = (UCHAR *)malloc(70000);
    OVERLAPPED ov;
    memset(&ov, 0, sizeof ov);
    ov.hEvent = CreateEventW(NULL, TRUE, FALSE, NULL);
    for (;;) {
        DWORD got = 0, err = 0;
        BOOL ok = ReadFile(p, buf, 70000, NULL, &ov);
        if (!ok && GetLastError() != ERROR_IO_PENDING)
            err = GetLastError();
        else if (!GetOverlappedResult(p, &ov, &got, TRUE))
            err = GetLastError();
        EnterCriticalSection(&rcs);
        if (err) {
            ULONG mark = 0xFFFFFFFFu;
            fwrite(&mark, 4, 1, pipe_in);
            fwrite(&err, 4, 1, pipe_in);
        } else {
            fwrite(&got, 4, 1, pipe_in);
            fwrite(buf, 1, got, pipe_in);
        }
        fflush(pipe_in);
        LeaveCriticalSection(&rcs);
        if (err) {
            InterlockedExchange(&pipe_dropped, 1);
            break;
        }
        InterlockedIncrement(&pipe_frames);
    }
    CloseHandle(ov.hEvent);
    free(buf);
    return 0;
}

typedef struct { const char *path; } HxArgs;

static DWORD WINAPI hx_writer(LPVOID arg)
{
    ULONG len, off = 0, n, count = 0;
    UCHAR *recs = slurp(((HxArgs *)arg)->path, &len);
    OVERLAPPED ov;
    memset(&ov, 0, sizeof ov);
    ov.hEvent = CreateEventW(NULL, TRUE, FALSE, NULL);
    while (recs && off + 4 <= len) {
        DWORD got = 0;
        memcpy(&n, recs + off, 4);
        if (!WritePipe(h, 0x01, recs + off + 4, n, NULL, &ov) && GetLastError() != ERROR_IO_PENDING)
            say("hx_write_failed=%lu", GetLastError());
        else if (!GetOvl(h, &ov, &got, TRUE) || got != n)
            say("hx_write_incomplete=%lu", GetLastError());
        else
            count++;
        off += 4 + n;
    }
    say("hx_written=%lu", count);
    CloseHandle(ov.hEvent);
    free(recs);
    return 0;
}

typedef struct { OVERLAPPED ov; UCHAR *buf; } Slot;

int main(int argc, char **argv)
{
    const char *out = arg(argc, argv, "out", ".");
    int K = atoi(arg(argc, argv, "reads", "2")), use_pipe = atoi(arg(argc, argv, "pipe", "0"));
    ULONG readlen = (ULONG)atol(arg(argc, argv, "readlen", "512"));
    ULONG small = (ULONG)atol(arg(argc, argv, "readlen_small", "0")), posted = 0;   /* every other read that size */
    long expect = atol(arg(argc, argv, "expect", "0")), expect_pipe = atol(arg(argc, argv, "expect_pipe", "0"));
    DWORD timeout = (DWORD)atol(arg(argc, argv, "timeout", "20000"));
    DWORD abort_at = (DWORD)atol(arg(argc, argv, "abort_at", "0"));
    int expect_disconnect = atoi(arg(argc, argv, "expect_disconnect", "0"));
    const char *reconnect = arg(argc, argv, "reconnect", NULL);
    HxArgs hxa = {arg(argc, argv, "hx", NULL)};
    const char *until = arg(argc, argv, "until", NULL);
    char path[MAX_PATH];
    HMODULE dll;
    HANDLE dummy, writer = NULL;
    Slot slots[4];
    int head = 0, count = 0, i, aborted = 0, use_proxy_ovl = 0, rc = 0;
    long got_ok = 0;
    DWORD start;
    ULONG v = 0, vl = 0;
    UCHAR cbuf[16];
    SETUP setup = {0xC0, 0x12, 0x3456, 0x789A, 8};

    InitializeCriticalSection(&rcs);
    sprintf(path, "%s\\hx_in.bin", out);
    hx_in = fopen(path, "wb");
    sprintf(path, "%s\\pipe_in.bin", out);
    pipe_in = fopen(path, "wb");
    sprintf(path, "%s\\result.txt", out);
    result = fopen(path, "w");
    if (!GetEnvironmentVariableW(L"HXU_LINK_PIPE", pipe_name, 256))
        wcscpy(pipe_name, L"\\\\.\\pipe\\hx-unbound-floor-link");

    if (atoi(arg(argc, argv, "reload", "0"))) {
        /* libusb's probe before the real session: load WinUSB, open and close the device, then free the DLL (its
           libusb_exit). The session below loads it again by the same name. */
        HMODULE first = LoadLibraryA(arg(argc, argv, "proxy", "WinUSB.dll"));
        IFACE h0 = NULL;
        HANDLE d0 = CreateEventW(NULL, TRUE, FALSE, NULL);
        Init_t init0 = first ? (Init_t)GetProcAddress(first, "WinUsb_Initialize") : NULL;
        Free_t free0 = first ? (Free_t)GetProcAddress(first, "WinUsb_Free") : NULL;
        if (!init0 || !free0) {
            say("load_failed=%lu", GetLastError());
            return 3;
        }
        say("probe_init=%d", init0(d0, &h0));
        say("probe_free=%d", free0(h0));
        say("probe_freelibrary=%d", FreeLibrary(first));
        CloseHandle(d0);
    }
    dll = LoadLibraryA(arg(argc, argv, "proxy", "WinUSB.dll"));
    if (!dll) {
        say("load_failed=%lu", GetLastError());
        return 3;
    }
    if (GetModuleFileNameA(dll, path, MAX_PATH))
        say("module=%s", path);
    Initialize = (Init_t)GetProcAddress(dll, "WinUsb_Initialize");
    Free_ = (Free_t)GetProcAddress(dll, "WinUsb_Free");
    AbortPipe = (Pipe_t)GetProcAddress(dll, "WinUsb_AbortPipe");
    ReadPipe = (Xfer_t)GetProcAddress(dll, "WinUsb_ReadPipe");
    WritePipe = (Xfer_t)GetProcAddress(dll, "WinUsb_WritePipe");
    GetOvl = (Ovl_t)GetProcAddress(dll, "WinUsb_GetOverlappedResult");
    SetPolicy = (SetPol_t)GetProcAddress(dll, "WinUsb_SetPipePolicy");
    GetPolicy = (GetPol_t)GetProcAddress(dll, "WinUsb_GetPipePolicy");
    Control = (Ctl_t)GetProcAddress(dll, "WinUsb_ControlTransfer");

    dummy = CreateEventW(NULL, TRUE, FALSE, NULL);
    if (!Initialize(dummy, &h)) {
        say("init_failed=%lu", GetLastError());
        return 3;
    }
    /* the forwarded functions: arguments and stack intact */
    say("forward_policy=%d", GetPolicy(h, 0x81, 3, &vl, &v) && vl == 4 &&
                                 v == (0xAB000000u | 0x8100u | 3u | ((ULONG)(ULONG_PTR)h & 0xF0000)));
    memset(cbuf, 0, sizeof cbuf);
    vl = 0;
    say("forward_control=%d", Control(h, setup, cbuf, sizeof cbuf, &vl, NULL) && vl == 8 && !memcmp(cbuf, &setup, 8));
    v = 0;
    SetPolicy(h, 0x81, 7, 1, &v);

    start = GetTickCount();
    if (use_pipe) {
        pipe = open_pipe(3000);
        say("pipe_connected=%d", pipe != INVALID_HANDLE_VALUE);
        if (pipe != INVALID_HANDLE_VALUE) {
            pipe_thread = CreateThread(NULL, 0, pipe_reader, pipe, 0, NULL);
            send_records(pipe, arg(argc, argv, "client", NULL));
        }
    } else {
        HANDLE p = open_pipe(300);
        say("pipe_present=%d", p != INVALID_HANDLE_VALUE);
        if (p != INVALID_HANDLE_VALUE)
            CloseHandle(p);
    }
    if (hxa.path)
        writer = CreateThread(NULL, 0, hx_writer, &hxa, 0, NULL);

    memset(slots, 0, sizeof slots);
    if (K < 1) K = 1;
    if (K > 4) K = 4;
    for (i = 0; i < K; i++) {
        slots[i].buf = (UCHAR *)malloc(readlen);
        slots[i].ov.hEvent = CreateEventW(NULL, TRUE, FALSE, NULL);
    }
    /* Like HX Edit, keep reads posted the whole time: until every expected transfer came, and the pipe's frames (or
       its drop) too. The proxy only reads once HX Edit does. */
    while (got_ok < expect ||
           (until && GetFileAttributesA(until) == INVALID_FILE_ATTRIBUTES && GetTickCount() - start < timeout) ||
           (use_pipe && pipe != INVALID_HANDLE_VALUE && !pipe_dropped &&
            (expect_disconnect || pipe_frames < expect_pipe) && GetTickCount() - start < timeout)) {
        Slot *s;
        DWORD n = 0, err = 0, w;
        BOOL ok;
        while (count < K) {
            Slot *q = &slots[(head + count) % K];
            HANDLE ev = q->ov.hEvent;
            ULONG len = small && posted % 2 ? small : readlen;
            memset(&q->ov, 0, sizeof q->ov);
            q->ov.hEvent = ev;
            posted++;
            if (!ReadPipe(h, 0x81, q->buf, len, NULL, &q->ov) && GetLastError() != ERROR_IO_PENDING) {
                say("read_failed=%lu", GetLastError());
                rc = 4;
                goto done;
            }
            count++;
        }
        s = &slots[head];
        w = WaitForSingleObject(s->ov.hEvent, 50);
        if (GetTickCount() - start > timeout && got_ok < expect) {
            say("timeout_after=%ld", got_ok);
            rc = 2;
            goto done;
        }
        if (abort_at && !aborted && GetTickCount() - start >= abort_at) {
            aborted = 1;
            say("abort_ok=%d", AbortPipe(h, 0x81));
            continue;
        }
        if (w != WAIT_OBJECT_0 || !HasOverlappedIoCompleted(&s->ov))
            continue;
        use_proxy_ovl = !use_proxy_ovl;
        ok = use_proxy_ovl ? GetOvl(h, &s->ov, &n, FALSE) : GetOverlappedResult(dummy, &s->ov, &n, FALSE);
        if (!ok)
            err = GetLastError();
        fwrite(&err, 4, 1, hx_in);
        fwrite(&n, 4, 1, hx_in);
        fwrite(s->buf, 1, n, hx_in);
        fflush(hx_in);
        if (!err)
            got_ok++;
        head = (head + 1) % K;
        count--;
    }
    if (use_pipe && pipe != INVALID_HANDLE_VALUE) {
        if (pipe_dropped && reconnect) {
            HANDLE p2;
            WaitForSingleObject(pipe_thread, 2000);
            CloseHandle(pipe);
            pipe = INVALID_HANDLE_VALUE;
            p2 = open_pipe(3000);
            say("reconnected=%d", p2 != INVALID_HANDLE_VALUE);
            if (p2 != INVALID_HANDLE_VALUE) {
                send_records(p2, reconnect);
                Sleep(300);
                CloseHandle(p2);
                Sleep(300);
            }
        }
        if (!expect_disconnect && pipe_frames < expect_pipe)
            rc = 5;
        if (expect_disconnect && !pipe_dropped)
            rc = 6;
    }
done:
    if (writer) {
        WaitForSingleObject(writer, 10000);
        CloseHandle(writer);
    }
    if (pipe != INVALID_HANDLE_VALUE) {
        CloseHandle(pipe);
        if (pipe_thread)
            WaitForSingleObject(pipe_thread, 2000);
    }
    say("pipe_frames=%ld", pipe_frames);
    say("pipe_dropped=%ld", pipe_dropped);
    say("free_ok=%d", Free_(h));
    for (i = 0; i < count; i++) {
        Slot *q = &slots[(head + i) % K];
        DWORD w = WaitForSingleObject(q->ov.hEvent, 3000);
        say("left_read_%d=%s", i, w == WAIT_OBJECT_0 ? ((LONG)q->ov.Internal == (LONG)0xC0000120L ? "cancelled" : "done")
                                                    : "STUCK");
    }
    {
        HANDLE p = open_pipe(0);
        say("pipe_after_free=%s", p == INVALID_HANDLE_VALUE ? "gone" : "PRESENT");
        if (p != INVALID_HANDLE_VALUE)
            CloseHandle(p);
    }
    say("received=%ld", got_ok);
    say("exit=%d", rc);
    fclose(hx_in);
    fclose(pipe_in);
    fclose(result);
    return rc;
}
