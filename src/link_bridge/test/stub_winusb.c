/* stub_winusb.c - a stand-in for the real winusb.dll in the proxy's offline tests (tests/test_link_bridge.py).

It plays the Floor's side from a scenario file. IN reads complete in order, the way the kernel completes them
(OVERLAPPED.Internal/InternalHigh, then the event). Every OUT transfer is written to a record file.

  HXU_STUB_SCENARIO  "HXS1", then records {u8 op, u32 n, data}: op 1 an IN transfer of n bytes, op 2 a pause of n ms,
                     op 3 the end (later reads stay pending until aborted)
  HXU_STUB_OUT       the OUT record: {u32 n, data} per transfer
  HXU_STUB_PID       the product ID in the device descriptor, hex (default 4248)
  HXU_STUB_DEVICE    instead of the scenario: a named pipe (message mode) to a simulated Floor in the test. Every OUT
                     transfer goes there as one message, and every message from it completes the next IN read.
*/
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef PVOID IFACE;
#define ST_PENDING 0x00000103L
#define ST_CANCELLED ((LONG)0xC0000120L)

typedef struct Rd { struct Rd *next; PUCHAR buf; ULONG len; LPOVERLAPPED ov; } Rd;

static CRITICAL_SECTION cs;
static Rd *head, *tail;
static HANDLE wake, server;
static volatile LONG stopping;
static FILE *outf;
static UCHAR *scen;
static ULONG scen_len;
static USHORT pid = 0x4248;
static int ready;
static HANDLE device = INVALID_HANDLE_VALUE;     /* HXU_STUB_DEVICE */
static CRITICAL_SECTION dcs;

static void complete(LPOVERLAPPED ov, LONG status, ULONG n)
{
    ov->InternalHigh = n;
    MemoryBarrier();
    ov->Internal = (ULONG_PTR)status;
    if (ov->hEvent)
        SetEvent(ov->hEvent);
}

static Rd *take(void)
{
    Rd *r;
    EnterCriticalSection(&cs);
    r = head;
    if (r) {
        head = r->next;
        if (!head)
            tail = NULL;
    }
    LeaveCriticalSection(&cs);
    return r;
}

static DWORD WINAPI serve(LPVOID unused)
{
    ULONG off = 4;
    (void)unused;
    while (off + 5 <= scen_len && !stopping) {
        UCHAR op = scen[off];
        ULONG n;
        memcpy(&n, scen + off + 1, 4);
        off += 5;
        if (op == 2) {
            Sleep(n);
        } else if (op == 3) {
            break;
        } else if (op == 1) {
            Rd *r;
            while ((r = take()) == NULL && !stopping)
                WaitForSingleObject(wake, 50);
            if (!r)
                break;
            if (n > r->len) {
                fprintf(stderr, "stub: a transfer of %lu bytes for a read of %lu\n", n, r->len);
                n = r->len;
            }
            memcpy(r->buf, scen + off, n);
            complete(r->ov, 0, n);
            free(r);
            off += n;
        }
    }
    return 0;
}

/* HXU_STUB_DEVICE: each message from the simulated Floor completes the oldest pending read. */
static DWORD WINAPI serve_device(LPVOID unused)
{
    UCHAR *buf = (UCHAR *)malloc(1 << 16);
    OVERLAPPED ov;
    (void)unused;
    memset(&ov, 0, sizeof ov);
    ov.hEvent = CreateEventW(NULL, TRUE, FALSE, NULL);
    while (!stopping) {
        DWORD got = 0;
        Rd *r;
        ResetEvent(ov.hEvent);
        if (!ReadFile(device, buf, 1 << 16, NULL, &ov) && GetLastError() != ERROR_IO_PENDING)
            break;
        if (!GetOverlappedResult(device, &ov, &got, TRUE))
            break;
        while ((r = take()) == NULL && !stopping)
            WaitForSingleObject(wake, 50);
        if (!r)
            break;
        if (got > r->len) {
            fprintf(stderr, "stub: a transfer of %lu bytes for a read of %lu\n", got, r->len);
            got = r->len;
        }
        memcpy(r->buf, buf, got);
        complete(r->ov, 0, got);
        free(r);
    }
    CloseHandle(ov.hEvent);
    free(buf);
    return 0;
}

static void to_device(const UCHAR *p, ULONG n)
{
    OVERLAPPED ov;
    DWORD got = 0;
    memset(&ov, 0, sizeof ov);
    ov.hEvent = CreateEventW(NULL, TRUE, FALSE, NULL);
    EnterCriticalSection(&dcs);
    if (WriteFile(device, p, n, NULL, &ov) || GetLastError() == ERROR_IO_PENDING)
        GetOverlappedResult(device, &ov, &got, TRUE);
    LeaveCriticalSection(&dcs);
    CloseHandle(ov.hEvent);
}

static void load(void)
{
    char path[MAX_PATH], v[16];
    FILE *f;
    if (ready)
        return;
    ready = 1;
    InitializeCriticalSection(&cs);
    wake = CreateEventW(NULL, FALSE, FALSE, NULL);
    if (GetEnvironmentVariableA("HXU_STUB_PID", v, sizeof v))
        pid = (USHORT)strtoul(v, NULL, 16);
    if (GetEnvironmentVariableA("HXU_STUB_OUT", path, sizeof path))
        outf = fopen(path, "wb");
    InitializeCriticalSection(&dcs);
    if (GetEnvironmentVariableA("HXU_STUB_DEVICE", path, sizeof path)) {
        DWORD start = GetTickCount(), mode = PIPE_READMODE_MESSAGE;
        while ((device = CreateFileA(path, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING, FILE_FLAG_OVERLAPPED,
                                     NULL)) == INVALID_HANDLE_VALUE && GetTickCount() - start < 5000)
            Sleep(20);
        if (device != INVALID_HANDLE_VALUE)
            SetNamedPipeHandleState(device, &mode, NULL, NULL);
        else
            fprintf(stderr, "stub: no simulated Floor at %s (error %lu)\n", path, GetLastError());
    } else if (GetEnvironmentVariableA("HXU_STUB_SCENARIO", path, sizeof path) && (f = fopen(path, "rb")) != NULL) {
        fseek(f, 0, SEEK_END);
        scen_len = (ULONG)ftell(f);
        fseek(f, 0, SEEK_SET);
        scen = (UCHAR *)malloc(scen_len);
        if (fread(scen, 1, scen_len, f) != scen_len)
            scen_len = 0;
        fclose(f);
    }
}

BOOL WINAPI WinUsb_Initialize(HANDLE file, IFACE *out)
{
    (void)file;
    load();
    *out = (IFACE)(ULONG_PTR)0x5157;
    stopping = 0;                       /* (a new session after a Free: libusb opens the device again) */
    if (!server)
        server = CreateThread(NULL, 0, device != INVALID_HANDLE_VALUE ? serve_device : serve, NULL, 0, NULL);
    return TRUE;
}

BOOL WINAPI WinUsb_GetDescriptor(IFACE h, UCHAR type, UCHAR index, USHORT lang, PUCHAR buf, ULONG len, PULONG got)
{
    UCHAR d[18] = {18, 1, 0, 2, 0, 0, 0, 64, 0x41, 0x0E, 0, 0, 0, 2, 1, 2, 3, 1};
    (void)h; (void)index; (void)lang;
    d[10] = (UCHAR)pid;
    d[11] = (UCHAR)(pid >> 8);
    if (type != 1 || len < 18) {
        SetLastError(ERROR_INVALID_PARAMETER);
        return FALSE;
    }
    memcpy(buf, d, 18);
    *got = 18;
    return TRUE;
}

BOOL WINAPI WinUsb_ReadPipe(IFACE h, UCHAR pipe, PUCHAR buf, ULONG len, PULONG got, LPOVERLAPPED ov)
{
    Rd *r;
    (void)h; (void)got;
    if (pipe != 0x81 || !ov) {
        SetLastError(ERROR_INVALID_PARAMETER);
        return FALSE;
    }
    r = (Rd *)calloc(1, sizeof *r);
    r->buf = buf;
    r->len = len;
    r->ov = ov;
    ov->Internal = ST_PENDING;
    ov->InternalHigh = 0;
    ResetEvent(ov->hEvent);
    EnterCriticalSection(&cs);
    if (tail)
        tail->next = r;
    else
        head = r;
    tail = r;
    LeaveCriticalSection(&cs);
    SetEvent(wake);
    SetLastError(ERROR_IO_PENDING);
    return FALSE;
}

BOOL WINAPI WinUsb_WritePipe(IFACE h, UCHAR pipe, PUCHAR buf, ULONG len, PULONG got, LPOVERLAPPED ov)
{
    (void)h;
    if (pipe != 0x01) {
        SetLastError(ERROR_INVALID_PARAMETER);
        return FALSE;
    }
    EnterCriticalSection(&cs);
    if (outf) {
        fwrite(&len, 4, 1, outf);
        fwrite(buf, 1, len, outf);
        fflush(outf);
    }
    LeaveCriticalSection(&cs);
    if (device != INVALID_HANDLE_VALUE)
        to_device(buf, len);
    if (!ov) {
        if (got)
            *got = len;
        return TRUE;
    }
    complete(ov, 0, len);
    SetLastError(ERROR_IO_PENDING);
    return FALSE;
}

static void abort_reads(void)
{
    Rd *r;
    while ((r = take()) != NULL) {
        complete(r->ov, ST_CANCELLED, 0);
        free(r);
    }
}

BOOL WINAPI WinUsb_AbortPipe(IFACE h, UCHAR pipe)
{
    (void)h;
    if (pipe == 0x81)
        abort_reads();
    return TRUE;
}

BOOL WINAPI WinUsb_GetOverlappedResult(IFACE h, LPOVERLAPPED ov, LPDWORD got, BOOL wait)
{
    (void)h;
    if (ov->Internal == ST_PENDING) {
        if (!wait) {
            SetLastError(ERROR_IO_INCOMPLETE);
            return FALSE;
        }
        WaitForSingleObject(ov->hEvent, INFINITE);
    }
    *got = (DWORD)ov->InternalHigh;
    if (ov->Internal == 0)
        return TRUE;
    SetLastError((LONG)ov->Internal == ST_CANCELLED ? ERROR_OPERATION_ABORTED : ERROR_GEN_FAILURE);
    return FALSE;
}

BOOL WINAPI WinUsb_SetPipePolicy(IFACE h, UCHAR pipe, ULONG type, ULONG len, PVOID value)
{
    (void)h; (void)pipe; (void)type; (void)len; (void)value;
    return TRUE;
}

/* Two the proxy only forwards: the tests check that arguments and the stack come through intact. */
BOOL WINAPI WinUsb_GetPipePolicy(IFACE h, UCHAR pipe, ULONG type, PULONG len, PVOID value)
{
    *(ULONG *)value = 0xAB000000u | ((ULONG)pipe << 8) | type | ((ULONG)(ULONG_PTR)h & 0xF0000);
    *len = 4;
    return TRUE;
}

typedef struct { UCHAR RequestType, Request; USHORT Value, Index, Length; } SETUP;

BOOL WINAPI WinUsb_ControlTransfer(IFACE h, SETUP setup, PUCHAR buf, ULONG len, PULONG got, LPOVERLAPPED ov)
{
    (void)h; (void)ov;
    if (len < sizeof setup)
        return FALSE;
    memcpy(buf, &setup, sizeof setup);
    *got = sizeof setup;
    return TRUE;
}

BOOL WINAPI WinUsb_Free(IFACE h)
{
    (void)h;
    stopping = 1;
    if (device != INVALID_HANDLE_VALUE)
        CancelIoEx(device, NULL);
    abort_reads();
    if (server) {
        WaitForSingleObject(server, 5000);
        CloseHandle(server);
        server = NULL;
    }
    /* The OUT record and the simulated Floor stay open: like the real WinUSB, the stub serves the next Initialize
       (each OUT transfer is flushed as it is written). The scenario starts again from its beginning. */
    return TRUE;
}
