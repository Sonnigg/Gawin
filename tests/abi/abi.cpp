// The C side of the C ABI test (tools/test_abi.py): compiled by clang for each target and linked into tests/abi/abi.gw.
// Every function takes and returns structs by value; Gawin must pass them exactly as clang does.
// Freestanding: no C library (structs are copied by hand, so no memcpy is needed).
#include <stdint.h>

#if defined(_WIN32) && defined(__i386__)
#define METHOD __stdcall        // COM methods are __stdcall on x86 (STDMETHODCALLTYPE)
#else
#define METHOD
#endif

extern "C" {

struct B1 { uint8_t a; };                        // 1 byte
struct B3 { uint8_t a, b, c; };                  // 3 bytes (odd size)
struct P2 { int32_t x, y; };                     // 8 bytes, integers (Win32 POINT)
struct F2 { float w, h; };                       // 8 bytes, two floats (an HFA; D2D1_SIZE_F)
struct F3 { float x, y, z; };                    // 12 bytes, three floats
struct D2 { double x, y; };                      // 16 bytes, two doubles
struct D4 { double a, b, c, d; };                // 32 bytes, an HFA of four doubles
struct M1 { int32_t a; float b; };               // 8 bytes, mixed
struct M2 { double d; int64_t n; };              // 16 bytes: SSE + INTEGER
struct M3 { int64_t a; float b, c; };            // 16 bytes: INTEGER + two floats
struct Rect { int32_t l, t, r, b; };             // 16 bytes (Win32 RECT)
struct Big { int64_t a, b, c; };                 // 24 bytes: in memory everywhere
struct Nest { P2 p; int32_t z; };                // 12 bytes, nested
struct Arr { uint8_t b[5]; };                    // 5 bytes, an array
#pragma pack(push, 1)
struct Pk { uint8_t a; int32_t b; };             // 5 bytes, packed (misaligned int)
#pragma pack(pop)

B1 b1_inc(B1 v) { v.a += 1; return v; }
B3 b3_rev(B3 v) { B3 r = {v.c, v.b, v.a}; return r; }
P2 p2_swap(P2 v) { P2 r = {v.y, v.x}; return r; }
F2 f2_scale(F2 v, float k) { F2 r = {v.w * k, v.h * k}; return r; }
F3 f3_sum(F3 a, F3 b) { F3 r = {a.x + b.x, a.y + b.y, a.z + b.z}; return r; }
D2 d2_add(D2 a, double k) { D2 r = {a.x + k, a.y + k}; return r; }
D4 d4_rev(D4 v) { D4 r = {v.d, v.c, v.b, v.a}; return r; }
M1 m1_mix(M1 v) { M1 r = {v.a * 2, v.b * 2}; return r; }
M2 m2_mix(M2 v) { M2 r = {v.d + 1.0, v.n + 1}; return r; }
M3 m3_mix(M3 v) { M3 r = {v.a + 1, v.c, v.b}; return r; }
Rect rect_grow(Rect v, int32_t d) { Rect r = {v.l - d, v.t - d, v.r + d, v.b + d}; return r; }
Big big_sum(Big a, Big b) { Big r = {a.a + b.a, a.b + b.b, a.c + b.c}; return r; }
Nest nest_mix(Nest v) { Nest r = {{v.z, v.p.x}, v.p.y}; return r; }
Arr arr_rev(Arr v) { Arr r; for (int i = 0; i < 5; i++) r.b[i] = v.b[4 - i]; return r; }
Pk pk_mix(Pk v) { Pk r; r.a = (uint8_t)(v.a + 1); r.b = v.b * 10; return r; }

// many arguments: registers run out and the rest goes on the stack
int64_t many(P2 a, F2 b, Big c, int32_t d, D2 e, M3 f, Rect g, double h, B3 i, D4 j) {
    return a.x + a.y + (int64_t)(b.w + b.h) + c.a + c.b + c.c + d + (int64_t)(e.x + e.y) + f.a + (int64_t)(f.b + f.c)
         + g.l + g.t + g.r + g.b + (int64_t)h + i.a + i.b + i.c + (int64_t)(j.a + j.b + j.c + j.d);
}

// callbacks: Gawin functions called from C
P2 call_cb(P2 (*cb)(P2, F2), P2 a, F2 b) { return cb(a, b); }
Big call_big(Big (*cb)(Big, int32_t), Big a) { return cb(a, 7); }
M3 gw_export(P2 a, D2 b);                        // defined in Gawin (`__ABI func`)
M3 call_export(void) { P2 a = {3, 4}; D2 b = {0.5, 1.5}; return gw_export(a, b); }

// a COM-style object: a vtable of METHODs, `this` first
struct IShape {
    virtual P2 METHOD pos() = 0;
    virtual F2 METHOD size() = 0;               // D2D1's GetSize() shape
    virtual Big METHOD big() = 0;
    virtual int32_t METHOD take(P2 p, F2 f, Big b) = 0;
};
struct Shape : IShape {
    int32_t base;
    constexpr Shape(int32_t b) : base(b) {}
    P2 METHOD pos() override { P2 r = {base, base + 1}; return r; }
    F2 METHOD size() override { F2 r = {(float)base * 0.5f, (float)base * 0.25f}; return r; }
    Big METHOD big() override { Big r = {base, base * 2, base * 3}; return r; }
    int32_t METHOD take(P2 p, F2 f, Big b) override { return base + p.x + p.y + (int32_t)(f.w + f.h) + (int32_t)(b.a + b.b + b.c); }
};
static Shape the_shape(10);                      // constant-initialized: no constructor runs
IShape* get_shape(void) { return &the_shape; }

}
