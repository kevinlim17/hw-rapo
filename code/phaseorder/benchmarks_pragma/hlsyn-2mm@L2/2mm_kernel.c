
void kernel_2mm(int ni,int nj,int nk,int nl,double alpha,double beta,double tmp[40][50],double A[40][70],double B[70][50],double C[50][80],double D[40][80])
{
#pragma HLS ARRAY_PARTITION variable=tmp type=cyclic factor=16 dim=2

#pragma HLS ARRAY_PARTITION variable=C type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=B type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=2

  int i;
  int j;
  int k;
//#pragma scop
/* D := alpha*A*B*C + beta*D */
  
  
  
  for (i = 0; i < 40; i++) {
    
    
    
    for (j = 0; j < 50; j++) {
#pragma HLS PIPELINE II=1

      tmp[i][j] = 0.0;
      
      for (k = 0; k < 70; ++k) {
        tmp[i][j] += alpha * A[i][k] * B[k][j];
      }
    }
  }
  
  
  
  for (i = 0; i < 40; i++) {
    
    
    
    for (j = 0; j < 80; j++) {
#pragma HLS PIPELINE II=1

      D[i][j] *= beta;
      
      for (k = 0; k < 50; ++k) {
        D[i][j] += tmp[i][k] * C[k][j];
      }
    }
  }
//#pragma endscop
}
