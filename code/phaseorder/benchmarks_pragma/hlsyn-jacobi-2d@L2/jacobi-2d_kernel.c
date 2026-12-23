
void kernel_jacobi_2d(int tsteps,int n,double A[90][90],double B[90][90])
{
#pragma HLS ARRAY_PARTITION variable=B type=cyclic factor=16 dim=2

#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=2

  int t;
  int i;
  int j;
//#pragma scop
  
  
  
  for (t = 0; t < 40; t++) {
    
    
    
    for (i = 1; i < 89; i++) {
#pragma HLS PIPELINE II=1

      
      for (j = 1; j < 89; j++) {
        B[i][j] = 0.2 * (A[i][j] + A[i][j - 1] + A[i][1 + j] + A[1 + i][j] + A[i - 1][j]);
      }
    }
    
    
    
    for (i = 1; i < 89; i++) {
#pragma HLS PIPELINE II=1

      
      for (j = 1; j < 89; j++) {
        A[i][j] = 0.2 * (B[i][j] + B[i][j - 1] + B[i][1 + j] + B[1 + i][j] + B[i - 1][j]);
      }
    }
  }
//#pragma endscop
}
