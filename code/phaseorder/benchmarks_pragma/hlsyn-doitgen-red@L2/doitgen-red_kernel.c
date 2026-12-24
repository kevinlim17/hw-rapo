
void kernel_doitgen(double A[25][20][30],double C4[30][30],double sum[30])
{
#pragma HLS ARRAY_PARTITION variable=C4 type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=3

  int r;
  int q;
  int p;
  int s;
//#pragma scop
  
  
  for (r = 0; r < 25; r++) {
    
    
    for (q = 0; q < 20; q++) {
      
      
      for (p = 0; p < 30; p++) {
#pragma HLS PIPELINE II=1

        double sum_tmp = 0.0;
	for (s = 0; s < 30; s++) {
          sum_tmp += A[r][q][s] * C4[s][p];
        }
	sum[p] = sum_tmp;
      }
      for (p = 0; p < 30; p++) {
#pragma HLS PIPELINE II=1

        A[r][q][p] = sum[p];
      }
    }
  }
//#pragma endscop
}
