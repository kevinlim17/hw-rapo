
void kernel_mvt(double x1[120], double x2[120], double y_1[120], double y_2[120], double A[120][120])
{
#pragma HLS ARRAY_PARTITION variable=y_2 type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=y_1 type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=2

#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=1

  int i;
  int j;
//#pragma scop
  
  
  
  for (i = 0; i < 120; i++) {
#pragma HLS PIPELINE II=1

    
    for (j = 0; j < 120; j++) {
      x1[i] += A[i][j] * y_1[j];
    }
  }
  
  
  
  for (i = 0; i < 120; i++) {
#pragma HLS PIPELINE II=1

    
    for (j = 0; j < 120; j++) {
      x2[i] += A[j][i] * y_2[j];
    }
  }
//#pragma endscop
}
