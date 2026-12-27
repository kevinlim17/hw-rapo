
void kernel_adi(int tsteps,int n,double u[60][60],double v[60][60],double p[60][60],double q[60][60])
{
#pragma HLS ARRAY_PARTITION variable=v type=cyclic factor=16 dim=2

#pragma HLS ARRAY_PARTITION variable=v type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=u type=cyclic factor=16 dim=2

#pragma HLS ARRAY_PARTITION variable=u type=cyclic factor=16 dim=1

#pragma HLS ARRAY_PARTITION variable=q type=cyclic factor=16 dim=2

#pragma HLS ARRAY_PARTITION variable=p type=cyclic factor=16 dim=2

  int t;
  int i;
  int j;
  double DX;
  double DY;
  double DT;
  double B1;
  double B2;
  double mul1;
  double mul2;
  double a;
  double b;
  double c;
  double d;
  double e;
  double f;
//#pragma scop
  DX = 1.0 / ((double )60);
  DY = 1.0 / ((double )60);
  DT = 1.0 / ((double )40);
  B1 = 2.0;
  B2 = 1.0;
  mul1 = B1 * DT / (DX * DX);
  mul2 = B2 * DT / (DY * DY);
  a = -mul1 / 2.0;
  b = 1.0 + mul1;
  c = a;
  d = -mul2 / 2.0;
  e = 1.0 + mul2;
  f = d;
  
  
  
  for (t = 1; t <= 40; t++) {
//Column Sweep
    
    
    
    for (i = 1; i < 59; i++) {
#pragma HLS PIPELINE II=1

      v[0][i] = 1.0;
      p[i][0] = 0.0;
      q[i][0] = v[0][i];
      
      for (j = 1; j < 59; j++) {
        p[i][j] = -c / (a * p[i][j - 1] + b);
        q[i][j] = (-d * u[j][i - 1] + (1.0 + 2.0 * d) * u[j][i] - f * u[j][i + 1] - a * q[i][j - 1]) / (a * p[i][j - 1] + b);
      }
      v[60 - 1][i] = 1.0;
/* Standardize from: for(j = 60 - 2;j >= 1;j--) {...} */
      
      for (j = 0; j <= 57; j++) {
        int _in_j_0 = 58 + -1 * j;
        v[_in_j_0][i] = p[i][_in_j_0] * v[_in_j_0 + 1][i] + q[i][_in_j_0];
      }
      j = 1 + -1;
    }
//Row Sweep
    
    
    
    for (i = 1; i < 59; i++) {
#pragma HLS PIPELINE II=1

      u[i][0] = 1.0;
      p[i][0] = 0.0;
      q[i][0] = u[i][0];
      
      for (j = 1; j < 59; j++) {
        p[i][j] = -f / (d * p[i][j - 1] + e);
        q[i][j] = (-a * v[i - 1][j] + (1.0 + 2.0 * a) * v[i][j] - c * v[i + 1][j] - d * q[i][j - 1]) / (d * p[i][j - 1] + e);
      }
      u[i][60 - 1] = 1.0;
/* Standardize from: for(j = 60 - 2;j >= 1;j--) {...} */
      
      for (j = 0; j <= 57; j++) {
        int _in_j = 58 + -1 * j;
        u[i][_in_j] = p[i][_in_j] * u[i][_in_j + 1] + q[i][_in_j];
      }
      j = 1 + -1;
    }
  }
//#pragma endscop
}
