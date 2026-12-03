# 2DOs

- writecompressed(n) shall be allowed to not be the last command in the stack too. its
  result on the stack is the image  reconstructed with the n-rank sums of the svd algorithm.
  see reconstructnpz.py.
  its only affecting the y part. so a write(jpeg,int) with an int from 1 to 100 for quality
  can still save file size.

- writecompressed(n) shall output every single time it run sucessfully. its a slow operation.

- write without arguments is needed

- fontcolorrgb(r,g,b)

- fontcolor(color) (11 colors from Edith Jeanblanc Miller plus navy, coal, brown, 
orange, cyan, yellow, red, black, silver, coal, grey, white, teal, magenta )



- turtle(code) turle draws the code in fontcolor

- fix grid

- mask

- crosshair(size) draws a unitcircle with 2 vertical axis over the whole picture

- axis("x-axis-name","y-axis-name") enlarges the picture and adds left and bottom an 
axis with names from stack

- matchtocolorpalette(hist-filename) : makes the picture colors maching to filename, if its a number 
als images with a higher number are fitted to the color profile of image number.
