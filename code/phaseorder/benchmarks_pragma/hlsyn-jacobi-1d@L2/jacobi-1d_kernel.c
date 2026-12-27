
void kernel_jacobi_1d(int tsteps,int n,double A[120],double B[120])
{
#pragma HLS ARRAY_PARTITION variable=B type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=1

  int t;
  int i;
//#pragma scop
  
  
  
  for (t = 0; t < 40; t++) {
#pragma HLS PIPELINE II=1

    
    for (i = 1; i < 120 - 1; i++) {
      B[i] = 0.33333 * (A[i - 1] + A[i] + A[i + 1]);
    }
    
    for (i = 1; i < 120 - 1; i++) {
      A[i] = 0.33333 * (B[i - 1] + B[i] + B[i + 1]);
    }
  }
//#pragma endscop
}
