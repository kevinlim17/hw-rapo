
void kernel_bicg(int m,int n,double A[124][116],double s[116],double q[124],double p[116],double r[124])
{
#pragma HLS ARRAY_PARTITION variable=s type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=p type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=2

  int i;
  int j;
//#pragma scop
  
  for (i = 0; i < 116; i++) {
#pragma HLS PIPELINE II=1

    s[i] = ((double )0);
  }
  
  
  
  for (i = 0; i < 124; i++) {
#pragma HLS PIPELINE II=1

    q[i] = 0.0;
    
    for (j = 0; j < 116; j++) {
      s[j] += r[i] * A[i][j];
      q[i] += A[i][j] * p[j];
    }
  }
//#pragma endscop
}
