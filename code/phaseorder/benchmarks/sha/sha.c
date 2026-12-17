/* HLS top around CHStone sha_stream(); digest exported through a port */
#include "sha.h"
#include "sha_core.c"
void sha(INT32 digest[5])
{
  int i;
  sha_stream ();
  for (i = 0; i < 5; i++)
    digest[i] = sha_info_digest[i];
}
