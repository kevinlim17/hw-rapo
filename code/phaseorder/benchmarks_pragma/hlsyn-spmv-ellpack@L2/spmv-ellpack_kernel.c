
void ellpack(double nzval[4940],int cols[4940],double vec[494],double out[494])
{
#pragma HLS ARRAY_PARTITION variable=vec type=cyclic factor=10 dim=1

#pragma HLS ARRAY_PARTITION variable=nzval type=cyclic factor=10 dim=1

  int i;
  int j;
  double Si;
  
  
  
  ellpack_1:
  for (i = 0; i < 494; i++) {
#pragma HLS PIPELINE II=1

    double sum = out[i];
    ellpack_2:
    for (j = 0; j < 10; j++) {
      Si = nzval[j + i * 10] * vec[cols[j + i * 10]];
      sum += Si;
    }
    out[i] = sum;
  }
}
