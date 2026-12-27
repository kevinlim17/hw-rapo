
void kernel_trmm(double alpha,double A[60][60],double B[60][80])
{
#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=1

//BLAS parameters
//SIDE   = 'L'
//UPLO   = 'L'
//TRANSA = 'T'
//DIAG   = 'U'
// => Form  B := alpha*A**T*B.
// A is MxM
// B is MxN
  
  
  
  for (int i = 0; i < 60; i++) {
    
    
    
    for (int j = 0; j < 80; j++) {
#pragma HLS PIPELINE II=1

      double sum = B[i][j];
#pragma HLS ARRAY_PARTITION variable=B type=cyclic factor=16 dim=1

      for (int k = 0; k < 60; k++) {
        if (k > i) {
          sum += A[k][i] * B[k][j];
        }
      }
      B[i][j] = alpha * sum;
    }
  }
}
