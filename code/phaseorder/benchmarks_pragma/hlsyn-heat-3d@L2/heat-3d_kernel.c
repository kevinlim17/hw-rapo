
void kernel_heat_3d(int tsteps,int n,double A[20][20][20],double B[20][20][20])
{
#pragma HLS ARRAY_PARTITION variable=B type=cyclic factor=16 dim=3

#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=3

  int t;
  int i;
  int j;
  int k;
//#pragma scop
  
  
  
  for (t = 1; t <= 40; t++) {
    
    
    for (i = 1; i < 20 - 1; i++) {
      
      
      for (j = 1; j < 20 - 1; j++) {
#pragma HLS PIPELINE II=1

        for (k = 1; k < 20 - 1; k++) {
          B[i][j][k] = 0.125 * (A[i + 1][j][k] - 2.0 * A[i][j][k] + A[i - 1][j][k]) + 0.125 * (A[i][j + 1][k] - 2.0 * A[i][j][k] + A[i][j - 1][k]) + 0.125 * (A[i][j][k + 1] - 2.0 * A[i][j][k] + A[i][j][k - 1]) + A[i][j][k];
        }
      }
    }
    
    
    for (i = 1; i < 20 - 1; i++) {
      
      
      for (j = 1; j < 20 - 1; j++) {
#pragma HLS PIPELINE II=1

        for (k = 1; k < 20 - 1; k++) {
          A[i][j][k] = 0.125 * (B[i + 1][j][k] - 2.0 * B[i][j][k] + B[i - 1][j][k]) + 0.125 * (B[i][j + 1][k] - 2.0 * B[i][j][k] + B[i][j - 1][k]) + 0.125 * (B[i][j][k + 1] - 2.0 * B[i][j][k] + B[i][j][k - 1]) + B[i][j][k];
        }
      }
    }
  }
//#pragma endscop
}
