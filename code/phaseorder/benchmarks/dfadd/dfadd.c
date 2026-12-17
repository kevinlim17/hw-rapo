/* HLS top around CHStone float64_add; loop taken from CHStone dfadd main() */
#include "softfloat.c"
void dfadd(const float64 a[46], const float64 b[46], float64 z[46])
{
  int i;
  for (i = 0; i < 46; i++)
    z[i] = float64_add(a[i], b[i]);
}
