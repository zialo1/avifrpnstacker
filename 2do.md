# 2DOs

- writecompressed(n) shall be allowed to not be the last command in the stack too. its
  result on the stack is the image  reconstructed with the n-rank sums of the svd algorithm.
  see reconstructnpz.py.
  its only affecting the y part. so a write(jpeg,int) with an int from 1 to 100 for quality
  can still save file size.

- mask

