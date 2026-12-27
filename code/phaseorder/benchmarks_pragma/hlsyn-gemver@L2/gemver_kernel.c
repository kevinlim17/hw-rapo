
void kernel_gemver(int n,double alpha,double beta,double A[120][120],double u1[120],double v1[120],double u2[120],double v2[120],double w[120],double x[120],double y[120],double z[120])
{
#pragma HLS ARRAY_PARTITION variable=y type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=x type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=v2 type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=v1 type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=2

#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=1

  int i;
  int j;
  
#pragma scop
  
  
  
  for (i = 0; i < 120; i++) {
#pragma HLS PIPELINE II=1

    
    for (j = 0; j < 120; j++) {
      A[i][j] += u1[i] * v1[j] + u2[i] * v2[j];
    }
  }
  
  
  
  for (i = 0; i < 120; i++) {
#pragma HLS PIPELINE II=1

    
    for (j = 0; j < 120; j++) {
      x[i] += beta * A[j][i] * y[j];
    }
  }
  
  for (i = 0; i < 120; i++) {
#pragma HLS PIPELINE II=1

    x[i] +=  z[i];
  }
  
  
  
  for (i = 0; i < 120; i++) {
#pragma HLS PIPELINE II=1

    
    for (j = 0; j < 120; j++) {
      w[i] += alpha * A[i][j] * x[j];
    }
  }
  
#pragma endscop
}
