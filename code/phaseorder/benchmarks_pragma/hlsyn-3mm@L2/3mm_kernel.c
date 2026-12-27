
void kernel_3mm(int ni,int nj,int nk,int nl,int nm,double E[40][50],double A[40][60],double B[60][50],double F[50][70],double C[50][80],double D[80][70],double G[40][70])
{
#pragma HLS ARRAY_PARTITION variable=F type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=E type=cyclic factor=16 dim=2

#pragma HLS ARRAY_PARTITION variable=D type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=C type=cyclic factor=16 dim=2

#pragma HLS ARRAY_PARTITION variable=B type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=A type=cyclic factor=16 dim=2

  int i;
  int j;
  int k;
//#pragma scop
/* E := A*B */
  
  
  
  for (i = 0; i < 40; i++) {
    
    
    
    for (j = 0; j < 50; j++) {
#pragma HLS PIPELINE II=1

      E[i][j] = 0.0;
      
      for (k = 0; k < 60; ++k) {
        E[i][j] += A[i][k] * B[k][j];
      }
    }
  }
/* F := C*D */
  
  
  
  for (i = 0; i < 50; i++) {
    
    
    
    for (j = 0; j < 70; j++) {
#pragma HLS PIPELINE II=1

      F[i][j] = 0.0;
      
      for (k = 0; k < 80; ++k) {
        F[i][j] += C[i][k] * D[k][j];
      }
    }
  }
/* G := E*F */
  
  
  
  for (i = 0; i < 40; i++) {
    
    
    
    for (j = 0; j < 70; j++) {
#pragma HLS PIPELINE II=1

      G[i][j] = 0.0;
      
      for (k = 0; k < 50; ++k) {
        G[i][j] += E[i][k] * F[k][j];
      }
    }
  }
//#pragma endscop
}
