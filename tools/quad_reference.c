// Reference for tests/run/quad_soft_float.gw: gcc -O1 quad_reference.c && ./a.out > tests/expected/quad_soft_float.out  (x86-64, libgcc __float128)
#include <stdio.h>
#include <stdint.h>
#include <string.h>
static uint64_t seed = 0x1234567887654321ULL;
static uint64_t rnd(void){ seed = seed*6364136223846793005ULL + 1442695040888963407ULL; return seed; }
typedef __float128 Q;
static Q mk(uint64_t hi, uint64_t lo){ unsigned __int128 v = ((unsigned __int128)hi<<64)|lo; Q q; memcpy(&q,&v,16); return q; }
static void bits(Q x, char* o){ unsigned __int128 v; memcpy(&v,&x,16); sprintf(o,"%016llx:%016llx",(unsigned long long)(v>>64),(unsigned long long)v); }
static Q operand(void){
  uint64_t r=rnd(), hi=rnd(), lo=rnd(); uint64_t kind=r%8; uint64_t h=hi;
  if(kind<4) h=(hi&0x8000FFFFFFFFFFFFULL)|((16383+(r>>8)%40-20)<<48);
  else if(kind==4) h=(hi&0x8000FFFFFFFFFFFFULL)|(((r>>8)%3)<<48);
  else if(kind==5) h=hi&0x8000FFFFFFFFFFFFULL;
  else if(kind==6) h=(hi&0x8000000000000000ULL)|(32767ULL<<48)|(((r>>9)%2==0)?0:1);
  return mk(h, kind==6?0:lo);
}
static const char* B(int b){return b?"true":"false";}
static int64_t sat_i64(Q a){ if (a!=a) return 0; if (a >= (Q)9223372036854775807.0Q) return INT64_MAX; if (a <= -(Q)9223372036854775808.0Q) return INT64_MIN; return (int64_t)a; }
static uint64_t sat_u64(Q a){ if (a!=a || a <= 0) return 0; if (a >= (Q)18446744073709551615.0Q) return UINT64_MAX; return (uint64_t)a; }
static int32_t sat_i32(Q a){ int64_t v=sat_i64(a); if(v>INT32_MAX) return INT32_MAX; if(v<INT32_MIN) return INT32_MIN; return (int32_t)v; }
int main(){ char s[8][64];
  for(int i=0;i<300;i++){ Q a=operand(), b=operand();
    bits(a+b,s[0]); bits(a-b,s[1]); bits(a*b,s[2]); bits(a/b,s[3]);
    printf("%s %s %s %s %s %s %s %s %s %s\n",s[0],s[1],s[2],s[3],B(a<b),B(a<=b),B(a==b),B(a>b),B(a>=b),B(a!=b));
    double d=(double)a; uint64_t db; memcpy(&db,&d,8);
    bits((Q)d,s[4]); bits((Q)(int64_t)rnd(),s[5]); bits((Q)rnd(),s[6]);
    printf("%016llx %lld %llu %d %s %s %s\n",(unsigned long long)db,(long long)sat_i64(a),(unsigned long long)sat_u64(a),sat_i32(a),s[4],s[5],s[6]);
  } }
