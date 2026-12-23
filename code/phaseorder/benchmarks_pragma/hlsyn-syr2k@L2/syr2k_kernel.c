

void kernel_syr2k(double alpha,double beta,double C[80][80],double A[80][60],double B[80][60])
{
#pragma HLS ARRAY_PARTITION variable=C type=cyclic factor=16 dim=2

#pragma HLS ARRAY_PARTITION variable=B type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=1

  int i;
  int j;
  int k;
//BLAS PARAMS
//UPLO  = 'L'
//TRANS = 'N'
//A is NxM
//B is NxM
//C is NxN
  
  
  
  for (i = 0; i < 80; i++) {
    
    for (j = 0; j < 80; j++) {
#pragma HLS PIPELINE II=1

      if (j <= i) {
        C[i][j] *= beta;
      }
    }
    
    
    
    for (k = 0; k < 60; k++) {
#pragma HLS PIPELINE II=1

      
      for (j = 0; j < 80; j++) {
        if (j <= i) {
          C[i][j] += A[j][k] * alpha * B[i][k] + B[j][k] * alpha * A[i][k];
        }
      }
    }
  }
}
