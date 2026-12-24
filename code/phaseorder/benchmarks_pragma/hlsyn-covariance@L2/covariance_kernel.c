

void kernel_covariance(int m,int n,double float_n,double data[100][80],double cov[80][80],double mean[80])
{
#pragma HLS ARRAY_PARTITION variable=mean type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=data type=cyclic factor=16 dim=2

#pragma HLS ARRAY_PARTITION variable=data type=cyclic factor=16 dim=1

  int i;
  int j;
  int k;
//#pragma scop
  
  
  
  for (j = 0; j < 80; j++) {
#pragma HLS PIPELINE II=1

    mean[j] = 0.0;
    
    for (i = 0; i < 100; i++) {
      mean[j] += data[i][j];
    }
    mean[j] /= float_n;
  }
  
  
  
  for (i = 0; i < 100; i++) {
#pragma HLS PIPELINE II=1

    
    for (j = 0; j < 80; j++) {
      data[i][j] -= mean[j];
    }
  }
  
  
  
  for (i = 0; i < 80; i++) {
    
    for (j = i; j < 80; j++) {
#pragma HLS PIPELINE II=1

      cov[i][j] = 0.0;
      
      for (k = 0; k < 100; k++) {
        cov[i][j] += data[k][i] * data[k][j];
      }
      cov[i][j] /= float_n - 1.0;
      cov[j][i] = cov[i][j];
    }
  }
//#pragma endscop
}
