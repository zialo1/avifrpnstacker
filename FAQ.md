# rpnimgstacker FAQ

## What is the name of the repository. Was is the python program doing?
The repository is called avifrpnstacker. The program is called rpnimgstacker.py. rpn stands for reverse polish notation. Its the way the stack is programmed. The program is a kind of image calculator, that works in batches. It works internally with the y u v planes of the avif file format. 

## What do I need to run it?

Use Python 3.15 or later, NumPy, Pillow, and the libavif tools `avifenc`
and `avifdec`. Both tools must be available on your shell's search path.
See [INSTALL](INSTALL) for setup. The examples use `python rpnimgstacker.py`
from the project directory. If you installed the package, use the
`rpnimgstacker` command instead.

## How do I process a folder?

```sh
python rpnimgstacker.py --input input --output output 'write(avif)'
```

The input folder must exist. The program processes matching files directly
inside it, in filename order, and creates the output folder if needed.
Outputs keep the input basename and use the extension selected by the write
command. The final message reports how many files were written.

## How do I process just one file?

Use `--inputfile` with the path to an AVIF, JPEG, or PNG image. The
extension sets the input type automatically. Give the output directory
with `--output` as usual. JPEG and PNG go through an AVIF conversion
before processing. PNG transparency is composited onto black.

```sh
python rpnimgstacker.py --inputfile input/photo.jpg --output output 'write(png)'
```

## How do I process a folder of PNGs?

Use `--inputtype png` with `--input`. It matches `.png` files directly
inside the folder, including uppercase extensions. PNG files go through
the AVIF working format before the stack runs.

```sh
./rpnimgstacker.py --input input --inputtype png --output output write invert
```

## Can I read JPEG and write PNG?

```sh
python rpnimgstacker.py --input input --output output --inputtype jpeg 'write(png)'
```

AVIF is the default input type. Both `--inputtype jpeg` and `--inputtype jpg` match `.jpg` and `.jpeg` files, including uppercase extensions. Both input formats use the same AVIF YUV working format. Use `write` or `write(avif)` for AVIF, `write(png)` for PNG, and `write(jpeg,90)` for JPEG. The JPEG quality must be an integer from 1 to 100, and output uses the `.jpg` extension.

## Which command runs first?

The command on the far right runs first. Put the write command at the far left so it runs after all edits. Quote commands containing parentheses, braces, semicolons, or spaces. Quote a literal `'*'` if you use scalar multiplication.

```sh
python rpnimgstacker.py --input input --output output 'write(avif)' 'flip(1)'
```

You can also separate commands with semicolons inside a quoted shell
argument. `'write;invert'` works like `write invert`. Semicolons inside
parentheses, braces, or quoted text stay part of the command.

## How do I preview the operation stack?

`--verbose` prints the resolved stack once in execution order, before the
first image is processed. It then prints `processing files ` and one dot
for each file processed successfully, wrapping after 60 dots. Per-file
messages appear on separate lines. The final processing time includes
loading, processing, and saving. `--dryrun` (also `--dry-run`) counts
matching files without decoding them or creating output files or directories. This count
includes matching files that a real run might fail to decode.

Combine the flags to preview both the stack and the number of matching
files. The preview reflects semicolon splitting and the default
`write(png)` added by `--fourierview` when you omit a write command.

Every run checks command syntax and value-stack requirements before
opening an image or creating the output directory. A stack error stops
the run. Checks that need actual image dimensions or pixels happen during
processing.

```sh
python rpnimgstacker.py --input input --output output --verbose --dryrun \
  'write;invert'
```

## How do I change only one channel?

Select the channel before the edit runs. This example selects Y, pushes its original minimum, and subtracts that value from each Y sample.

```sh
python rpnimgstacker.py --input input --output output 'write(avif)' dec '{min}' 'select(y)'
```

Use `select(uv)` for both chroma channels or `deselect` to restore all available channels. `{min}`, `{max}`, `{mean}`, and `{average}` require one selected channel and use its samples from before any commands ran. `bounded` clips every channel to 0–255.

## How do I make a negative of each image?

```sh
python rpnimgstacker.py --input input --output output write invert
```

`invert` makes dark areas light, light areas dark, and reverses chroma
around the neutral point. It respects channel selection. Use
`write invert 'select(y)'` to invert only the Y plane.

## Why does `-` say “two values are required on the stack”?

The `-` operator subtracts two numbers already on the value stack. To subtract one number from each selected sample, use `dec`. Its counterparts are `inc`, `mul`, and `div`.

## How do I resize by a percentage?

`resize%(20)` scales the current width and height to 20%. Use a whole
percentage from 1 to 999. Dimensions round to the nearest pixel, with a
minimum of one pixel on each side.

```sh
./rpnimgstacker.py --input input --output output write 'resize%(20)'
```

## Why did rotation make the output larger?

Rotation keeps the image centered and extends each canvas dimension to at least 1.5 times the longest side. Opposite edges receive equal padding. Added samples are zero. Use `crop` after rotation to return to the original input bounds.

```sh
python rpnimgstacker.py --input input --output output 'write(avif)' crop 'rotate(15)'
```

Use `crop(x1,y1,x2,y2)` for a specific box. Coordinates are zero-based and relative to the original input. The right and bottom edges are exclusive.

## How do I draw a grid?

`grid(x,y)` draws one-pixel vertical lines at `x`, `2x`, and so on, and
horizontal lines at `y`, `2y`, and so on. Both spacings are positive
integers in pixels. A color name at the top of the stack is popped and
applied to the selected channels. The default is Y=222 in 8-bit units.

```sh
./rpnimgstacker.py --input input --output output \
  'write(png)' 'grid(50,30)' '"blue-green"'
```

## How do I add a crosshair or labeled axes?

`crosshair(2)` draws a centered circle with a radius of two pixels and extends the horizontal and vertical lines to the image edges. The circle and lines use a stroke width of 2% of the radius, rounded to the nearest pixel with a one-pixel minimum. The white overlay follows channel selection.

`axis("Time (s)","Height (m)")` expands the canvas to put the horizontal axis below the image and the vertical axis on the left. The labels use the current font color, which defaults to white. The margins are black.

```sh
python rpnimgstacker.py --input input --output output \
  'write(png)' 'axis("Time (s)","Height (m)")' 'crosshair(2)'
```

Use bare `axis` to pop the X label first and the Y label second. For example,
`axis '"Time (s)"' '"Height (m)"'` uses the two quoted strings as axis labels.

## How do I set a label's text, size, and position?

Use `label(text)` for literal text or bare `label` to pop a string,
number, or tuple from the value stack. `setfocus(x,y)` sets the position from the upper-left corner
in pixels. `fontsize(n)` sets the size for the next label or axis labels
and is reused until you set another size. The initial size is 12 pixels.

```sh
python rpnimgstacker.py --input input --output output \
  'write(png)' 'label(Example)' 'fontsize(18)' 'setfocus(12,12)'
```

Position commands use the image dimensions at that point in the stack.
`{center}` selects the center. Combine horizontal `left`, `center`, or
`right` with vertical `top`, `center`, or `bottom` for the nine positions.
Both orders work, for example `{centerleft}` and `{leftcenter}`, or
`{rightbottom}` and `{bottomright}`.

Edge positions sit 10% of the image width or height inward from the
outermost pixel, with the inset rounded down. Bare `setfocus` pops the
coordinate pair when it is on top of the stack. Otherwise it resets the
focus to `(0,0)`.

```sh
./rpnimgstacker.py --input input --output output \
  'write(png)' 'label(Center)' setfocus '{center}'
```

## How do I label each file with its position in the batch?

```sh
python rpnimgstacker.py --input input --output output \
  write label 'f"{}/{}"' '{number}' '{total}'
```

`{number}` is the file's one-based position in the sorted list of matching inputs. `{total}` and `{count}` both give the length of that list. An unreadable matching file still occupies its position in the list.

`f"..."` takes the top value for the first field, the next value for the second field, and so on. It pushes the finished string for a command such as bare `label`. Use `{:.2f}` or `{%.2f}` for two decimal places and double braces for literal braces. Bare `write` saves AVIF.

## How do I draw in color?

`fontcolor(navy)` picks a named color. The palette uses the eleven hues
from Edith Jean Blanc Miller's color wheel, plus navy, silver, coal,
white, brown, violet, black, cyan, magenta, and olive. The Miller hues use
approximate sRGB values based on the names in her patent.
[Color Harmony Selection System](https://patents.google.com/patent/US2665503A/en)

`fontcolorrgb(242,94,41)` sets exact RGB values from 0 to 255. The current
color applies to labels, axis names, and turtle strokes. White is the
default. Run `--help-with-stack` to see every accepted name.

Bare `fontcolor` pops a color name from the value stack. Pair it with
`randommillerhue` to pick one of Miller's eleven hues. Each occurrence
in the stack gets a distinct hue and reuses it for every image in the
batch. The twelfth and later occurrences push `black`.

```sh
python rpnimgstacker.py --input input --output output \
  'write(png)' 'turtle(forward(60);right(90);forward(35))' \
  'setfocus(20,20)' fontcolor randommillerhue
```

Each `turtle(...)` starts at the current focus with its pen down, facing right, with a one-pixel stroke. Separate drawing calls with semicolons or line breaks. Use `forward`, `backward`, `left`, `right`, `goto(x,y)`, `setheading(degrees)`, `penup()`, `pendown()`, `pensize(pixels)`, or `circle(radius[,extent])`. Distances are in pixels and turns are in degrees. Absolute coordinates use the top-left image origin, with Y increasing downward.

To repeat strokes inside `turtle(...)`, use a counted
`for i in range(start, stop)` loop. The stop is exclusive. Use the loop
variable in drawing arguments, such as `forward(10*i)`. Separate the loop
from preceding drawing calls with a line break.

```sh
./rpnimgstacker.py --inputfile input.avif --output output \
  'write(png)' 'turtle(setheading(-90)
for i in range(1, 701): left(200); forward(10*i))' 'setfocus(160,100)'
```

## How do I match colors to a reference image?

```sh
python rpnimgstacker.py --extractcolorpallet reference.avif
python rpnimgstacker.py --input input --output output \
  write 'matchtocolorpalette(reference.avif.palette.json)'
```

Palette extraction accepts AVIF, JPEG, and PNG. It stores up to 64 dominant
RGB colors with pixel counts and channel histograms for matching.
`--extractcolorpalette` is an alias for `--extractcolorpallet`. By default,
the tool saves the palette beside the reference image. Use `--output` to
choose another folder. If you supply `--input`, relative reference paths
are resolved inside it. Fully transparent pixels are excluded.

Use `matchtocolorpalette(2)` to take the second matching input file's color profile from the same point in the stack and apply it to files 3 onward. Files 1 and 2 keep their colors at this step. Input positions are one-based and follow filename sort order. By default all available channels are matched. Use `select(y)` before matching to adjust only luminance on YUV images.

## How do I view an image's Fourier spectrum?

```sh
python rpnimgstacker.py --input input --output output --fourierview
```

This adds a 400-pixel panel on the right and pads the canvas to at least 600 pixels high. The top, middle, and bottom rows show the magnitude and phase for the corresponding horizontal thirds. Each spectrum comes from the horizontal Fourier transform of that band's average luminance across rows. The axes intersect at the center of each plot and use the same lengths in both columns. The plots show negative and positive frequencies in cycles per pixel, with phase in degrees. White lines at Y=240 in 8-bit images mark the boundaries between the bands.

The option uses the image after stack operations and writes PNG by default. Use `'write(avif)'` or `'write(jpeg,90)'` for another output format.

## How do I combine a batch into one image?

Put `[add:writelater]` between the edits you want to run on each image and the edits you want to run once on the sum. It adds the current Y, U, and V samples to one running sum. The contributing images must have matching dimensions and color formats.

This example averages the batch and writes one AVIF. Commands run from right to left, so `div` runs once after the sum is complete.

```sh
python rpnimgstacker.py --input input --output output \
  'write(avif)' div '{count}' '[add:writelater]'
```

The output takes the name of the last image that contributed. The sum retains values above the output range until export. Use the division example when every matching input contributes, since `{count}` counts matching files before processing starts. If the stack has no output command, the sum stays in memory and the program writes zero files.

## How do I save and reconstruct a compressed grayscale image?

Put `writecompressed(n)` at the far left of the stack to save the top
`n` singular values and vectors from the Y plane as a ZIP-compressed
`.npz` archive. Choose a rank between 1 and the smaller image dimension.
The program prints a confirmation with the filename and rank after each
successful save.

```sh
python rpnimgstacker.py --input input --output output 'writecompressed(8)'
python reconstructnpz.py
```

The reconstruction script reads `output/*.npz` relative to the current
directory and writes an 8-bit grayscale PNG beside each archive.

## Why does the program report zero files written?

Check that the input folder contains files matching `--inputtype` and
that the far-left command writes an output, such as `write`, `write(png)`,
`write(jpeg,90)`, or `writecompressed(8)`. With `--fourierview`, PNG output
is added by default. Look for file-specific errors before the total. Batch
processing supports still AVIF images without alpha or container transforms.

## Where can I find more commands and run the tests?

```sh
python rpnimgstacker.py --help
python rpnimgstacker.py --help-with-stack
python rpnimgstacker.py --version
make check
```

`make test` is an alias for `make check`.


