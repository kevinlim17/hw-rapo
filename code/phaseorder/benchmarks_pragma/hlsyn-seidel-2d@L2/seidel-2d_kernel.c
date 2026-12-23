
void kernel_seidel_2d(int tsteps,int n,double A[120][120])
{
#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=2

  int t;
  int i;
  int j;
//#pragma scop
  
  
  
  for (t = 0; t <= 39; t++) {
    
    
    
    for (i = 1; i <= 118; i++) {
#pragma HLS PIPELINE II=1

      
      for (j = 1; j <= 118; j++) {
        A[i][j] = (A[i - 1][j - 1] + A[i - 1][j] + A[i - 1][j + 1] + A[i][j - 1] + A[i][j] + A[i][j + 1] + A[i + 1][j - 1] + A[i + 1][j] + A[i + 1][j + 1]) / 9.0;
      }
    }
  }
//#pragma endscop
}
