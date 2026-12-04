# rpnimgstacker

rpnimgstacker processes AVIF, JPEG, and PNG images in batches. It applies
a stack of operations for image edits, overlays, palette matching, and
Fourier views. It exports AVIF, PNG, JPEG, or compressed luminance data.

## How images are represented

rpnimgstacker uses the AVIF sample planes Y, U, and V as its internal
representation. JPEG and PNG inputs are encoded as temporary AVIF files
before any stack operations run. PNG transparency is composited onto black.

- **Y** is luma, the brightness component. Higher Y values are brighter.
- **U** (Cb) is blue-difference chroma. Values above neutral add a blue
  bias relative to luma. Values below neutral shift toward yellow.
- **V** (Cr) is red-difference chroma. Values above neutral add a red
  bias relative to luma. Values below neutral shift toward cyan.

In an 8-bit image, neutral U and V are both 128. Full-range samples
span 0–255. In limited-range images, the nominal ranges are 16–235
for Y and 16–240 for U and V. Higher bit depths use more sample levels.
Monochrome images have only a Y plane. In an identity-matrix AVIF,
the three planes carry green, blue, and red, respectively.

AVIF stands for AV1 Image File Format. The Alliance for Open Media (AOMedia)
publishes the standard. The AVIF 1.2.0 specification carries the notice
“Copyright 2025, AOM.”
[AVIF on Wikipedia](https://en.wikipedia.org/wiki/AVIF) ·
[Alliance for Open Media’s AVIF page](https://aomedia.org/specifications/avif/) ·
[AVIF 1.2.0 specification](https://aomediacodec.github.io/av1-avif/v1.2.0.html)

Run `rpnimgstacker --version` to see the installed version. In a source
checkout, the version is also listed in [pyproject.toml](pyproject.toml).

See [INSTALL](INSTALL) for setup, testing, and source archives, and
[FAQ.md](FAQ.md) for usage examples. The Gherkin feature files in
[doc/](doc/) describe expected behavior. Run
`rpnimgstacker --help-with-stack` for the operation reference.
[NEWS](NEWS) lists user-visible changes.
A repository checkout includes an example AVIF in `input/`. The script
`reconstructnpz.py` rebuilds grayscale PNGs from archives in `output/`.

## Command-line help

Run this command to list input, output, and processing options.

```sh
./rpnimgstacker.py --help
```

```text
usage: rpnimgstacker [-h] [--version] [--help-with-stack] [--input INPUT |
                     --inputfile INPUTFILE] [--output OUTPUT]
                     [--inputtype {avif,jpeg,jpg,png}] [--verbose] [--dryrun]
                     [--extractcolorpallet FILENAME | --fourierview]
                     [commands ...]

Process AVIF, JPEG, and PNG images in batches with an operation stack.

positional arguments:
  commands              Operation stack from bottom to top (last argument runs
                        first)

options:
  -h, --help            show this help message and exit
  --version             show program's version number and exit
  --help-with-stack     Show stack syntax and available image operations and
                        exit
  --input INPUT         Input directory
  --inputfile INPUTFILE
                        Process one AVIF, JPEG, or PNG image
  --output OUTPUT       Output directory
  --inputtype {avif,jpeg,jpg,png}
                        Input type (directory default: avif). For --inputfile,
                        defaults to the file extension.
  --verbose             Print the stack in execution order and show file
                        progress
  --dryrun, --dry-run   Preview the run without processing images or writing
                        output
  --extractcolorpallet, --extractcolorpalette FILENAME
                        Save a reference image's colors and histograms as JSON
  --fourierview         Append Fourier magnitude and phase plots (default PNG)

Use --help-with-stack for the operation reference.
Report bugs at https://github.com/zialo1/imgrpnstacker/issues
Project home page: https://github.com/zialo1/imgrpnstacker
```

## Examples

- [Rotate a text label](#label-each-image-with-hello-world-rotated-45)
- [Label images with a counter](#label-each-image-with-a-counter)
- [Draw a nine-pointed star](#draw-a-nine-pointed-star)
- [Average a batch](#average-a-batch-of-images)
- [Add labeled axes](#add-labeled-axes)
- [More examples](EXAMPLES.md)
- [View the complete stack help](#view-the-complete-stack-help)

### Label each image with “Hello World!” rotated 45°

With `input.avif` in the current directory, choose a Miller hue, draw a
label on a rotated image, then rotate back and crop to the original bounds.

```sh
python rpnimgstacker.py --verbose --input inputdir --output outputdir \
'write;crop;rotate(-45);label;f"Hello World!";setfocus;{center};fontsize(80);fontcolor;randommillerhue;rotate(45)'
```

The stack runs from right to left. `--verbose` shows the order before
processing begins.

```text
Stack (execution order)
  randommillerhue
  fontcolor
  fontsize(80)
  rotate(45)
  {center}
  setfocus
  f"hello world!"
  label
  rotate(-45)
  crop
  write
```

In this example, `{center}` pushes the center of the rotated image.
Bare `setfocus` takes that coordinate pair as the starting point for the
label. Use any of these positions in place of `{center}`.

| Position | Left | Center | Right |
| --- | --- | --- | --- |
| Top | `{lefttop}`, `{topleft}` | `{centertop}`, `{topcenter}` | `{righttop}`, `{topright}` |
| Center | `{leftcenter}`, `{centerleft}` | `{center}`, `{centercenter}` | `{rightcenter}`, `{centerright}` |
| Bottom | `{leftbottom}`, `{bottomleft}` | `{centerbottom}`, `{bottomcenter}` | `{rightbottom}`, `{bottomright}` |

The edge positions are inset by 10% of the current width or height,
rounded down to whole pixels.

### Label each image with a counter

With 29 matching files, the second image is labeled `[img 2/29|`.

```sh
python rpnimgstacker.py --input inputdir --output outputdir \
  'write;label;f"[img {}/{}|"; {number}; {total}'
```

`f"..."` builds the string from the file number and total. Bare `label`
pops the string and draws it on the image.

### Draw a nine-pointed star

Draw a nine-pointed star from the image center in a randomly chosen hue
from Edith Jeanblanc Miller’s color system (1950). The turtle turns 200°
before each of its 700 moves and increases the distance by two pixels each
time. The command then scales the image to 8% before saving. Keep the line
break between `setheading(-90)` and the `for` loop.

```sh
python rpnimgstacker.py --inputfile input.avif --output output \
  'write(png);resize%(8);turtle(setheading(-90)

for i in range(1, 701): left(200); forward(2*i));' \
  'fontcolor;randommillerhue;setfocus;{center}'
```

![Nine-pointed turtle star on the resized image](doc/uto9star.png)

### Average a batch of images

Use this stack when every matching image contributes to the average.
The input images must have the same dimensions and color format.

```sh
python rpnimgstacker.py --input input --output output \
  'write(avif)' div '{count}' '[add:writelater]'
```

`[add:writelater]` sums the batch, then `div` divides the sum by the input
count. The output takes the last contributing image's filename.

### Add labeled axes

Push the two labels as quoted text. Bare `axis` pops the X label first
and the Y label second, then draws the axes below and to the left of the
image.

```sh
./rpnimgstacker.py --input input --output output \
  'write(png)' axis '"Time (s)"' '"Height (m)"'
```

### View the complete stack help

Run this command for the operation syntax and accepted color names.

```sh
./rpnimgstacker.py --help-with-stack
```

```text
Image processing stack

Command order
  Commands run from right to left, once per image. Put the output
  command first on the command line to save the processed result.
  Use --inputtype jpeg or --inputtype png to select a folder's input
  format. Processing uses AVIF sample planes for all input formats.
  Quote commands containing parentheses, braces, semicolons or spaces.
  Semicolons at the top level separate commands, as in 'write;invert'.

Channels
  select(y), select(uv)  Select any combination of available Y, U and V.
  deselect              Restore all available channels (the default).
  {min}, {max}, {mean}, {average}
                        Push a statistic from exactly one selected channel.
                        Statistics use the original image samples.
                        {average} is an alias for {mean}.

Values and arithmetic
  42, -3.5              Push a number onto the value stack.
  {number}              Push the current file's one-based position in
                        the sorted list of matching inputs.
  {total}, {count}      Push the total number of matching input files.
  f"{}/{%.2f}"          Build a string dynamically from the current
                        stack values and push it onto the value stack.
                        Each field pops one value, top of stack first.
                        Use {} or {:.2f} for Python formatting, {%.2f}
                        for percent formatting, and {{ or }} for braces.
  +, -, *, /            Pop two numbers and push the result. The first
                        number popped is the right-hand operand.
  inc, dec, mul, div    Pop one number and add, subtract, multiply or
                        divide each selected sample by that number.
  bounded               Clip all channel samples to the range 0–255.

Image operations
  sharpen(x)            Sharpen selected channels with positive values
                        or soften them with negative values. Use an
                        integer from -100 to 100. Zero leaves them alone.
  invert                Invert selected channels to make an image
                        negative. Neutral chroma stays neutral.
  blackwhite            Convert the whole image to grayscale with a
                        gentle, adaptive luminance contrast adjustment.
  sobel, scobel         Replace selected samples with their 3×3 Sobel
                        gradient magnitudes. Edges use repeated samples.
  noise(alpha)          Add zero-mean Gaussian noise to selected channels.
                        Alpha is the standard deviation in sample units
                        and must be nonnegative. Zero leaves the image
                        unchanged.
  resize(width,height)  Resample all channels with Lanczos to the exact
                        dimensions. Width and height must be positive
                        integers. The aspect ratio can change.
  resize%(n)            Scale both current dimensions to n%, using an
                        integer from 1 to 999. Round to the nearest
                        pixel with a one-pixel minimum.
  crop                  Crop to the input image's original bounds.
  crop(x1,y1,x2,y2)      Crop all channels using coordinates relative to
                        the original input. Bounds are scaled and
                        rounded after resize. Right and bottom are
                        exclusive.
  rotate(degrees)       Rotate selected channels clockwise about
                        the center.
                        Both sides grow to at least 1.5 times the longest
                        side. Opposite edges receive equal padding, filled
                        with zero in every channel. Unselected channels
                        are padded without rotating.
  flip(0), flip(1)      Flip selected channels top to bottom or
                        left to right, respectively.
  grid(x,y)             Draw vertical lines every x pixels and
                        horizontal lines every y pixels, starting at
                        the first positive offset. Pop a color name if
                        the top value is a string. Otherwise use Y=222
                        in 8-bit units. Grid respects channel selection.
  matrix(1,2;3)         Push a matrix. Commas separate columns and
                        semicolons start rows. Short rows get right-side
                        zero padding, so this pushes [[1, 2], [3, 0]].
  kernel                Pop a matrix and convolve each selected channel.
                        The kernel repeats edge samples and uses the
                        weights as supplied.

Focus positions
  These commands push an (x,y) tuple for the current image. Bare setfocus
  pops the tuple and uses it as the drawing position. Coordinates start
  at the upper-left pixel. Edge positions sit 10% of the width or height
  inward from the corresponding outermost pixel, rounded down.

  {topleft} {topcenter} {topright} {bottomleft} {bottomcenter} {bottomright}

  Example: setfocus '{topright}' pushes the position first, then uses it.

Labels and overlays
  matchtocolorpalette(file)
                        Match selected channels to an extracted palette.
  matchtocolorpalette(n)
                        Use the nth input's colors for later files. The
                        reference is sampled at this point in the stack.
  crosshair(n)          Draw a centered white circle of radius n pixels
                        with perpendicular axes across the full image.
                        Use a positive integer radius. Stroke width
                        is 2% of the radius, rounded to at least 1 pixel.
  axis("x name","y name")
                        Add labeled axes on black margins at the bottom
                        and left. The Y label is vertical.
  axis                  Pop the X then Y labels from the stack. Push
                        labels as quoted text, such as '"Time (s)"'.
                        Axis labels use the same font sizing as label().
  setfocus              Pop an (x,y) tuple and use it as the focus.
                        If no coordinate tuple is on top, use (0,0).
  setfocus(x,y)         Set the focus explicitly in pixels.
  fontsize(size)        Push a positive integer font size in pixels.
  fontcolorrgb(r,g,b)   Set the label and turtle color with RGB values
                        from 0 to 255. The initial color is white.
  fontcolor(color)      Set the color by name, such as navy or blue-green.
  fontcolor             Pop a color name from the value stack and use it.
  randommillerhue       Push a random Miller hue unique to this stack
                        position and shared by every image in the batch.
                        After eleven such positions, push black.
  turtle(code)          Draw in the current color from setfocus(x,y).
                        Use drawing calls separated by semicolons, e.g.
                        turtle(forward(40);right(90);forward(20)).
                        A for i in range(...) loop can repeat drawing
                        calls and use i in numeric expressions.
  label                 Pop and draw a string, number, or tuple.
  label(text)           Draw literal text on selected channels. Use the
                        font size at the top of the stack if present,
                        otherwise reuse the current size (initially 12).
                        The baseline starts at (x, y + size). Skip the
                        entire label if it extends past the right edge.

Batch operations
  [add:writelater]      Add the current Y, U and V samples of each image
                        to one running sum. The dimensions and color
                        formats must match. The stack pauses here for
                        each image and resumes once on the completed
                        sum. A write command saves one file named after
                        the last contributing image.
  To average a batch in which every matching image contributes:
    'write(avif)' div '{count}' '[add:writelater]'

Output
  write                 Save an AVIF image in the output folder.
  write(avif), write(png)
                        Save processed images in the output folder.
                        Without an output command, no files are saved.
  write(jpeg,quality)    Save a JPEG image with integer quality 1–100.
  writecompressed(n)    Save the current Y plane's top n SVD components
                        in a compressed .npz as U, S and Vt. Reconstruct
                        Y with (U * S) @ Vt. Rank n must be between 1
                        and the smaller image dimension.
```

Copyright © 2026 Aha80

Aha80 licenses rpnimgstacker under the Python License 2.0.1 (`Python-2.0.1`).
See [COPYING](COPYING) for the license text.
