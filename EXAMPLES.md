# More Examples

- [Rotate a text label](README.md#label-each-image-with-hello-world-rotated-45)
- [Label images with a counter](README.md#label-each-image-with-a-counter)
- [Draw a nine-pointed star](README.md#draw-a-nine-pointed-star)
- [Average a batch](README.md#average-a-batch-of-images)
- [Process a single PNG](#process-png-images)
- [Read and write PNG files](#read-and-write-png-files)
- [Subtract minimum luminance](#subtract-the-minimum-luminance-from-each-image)
- [Apply a Laplacian kernel](#apply-a-laplacian-kernel)
- [Compress luminance with SVD](#compress-luminance-with-svd)

## Process PNG images

Use `--inputfile` to select one PNG. The extension sets the input type,
and `--output` names the destination folder.

```sh
python rpnimgstacker.py --inputfile input.png --output output write invert
```

This example inverts the image and saves `output/input.avif`.

## Read and write PNG files

To process all PNG files directly inside a folder, including uppercase
`.PNG` extensions, use `--inputtype png`. This example flips each image
horizontally.

```sh
python rpnimgstacker.py --input input --inputtype png --output output 'write(png)' 'flip(1)'
```

## Subtract the minimum luminance from each image

For each image, the command subtracts the minimum Y value from every
sample in the Y plane, then saves the result as a JPEG at quality 60.

```sh
python rpnimgstacker.py --input input --output output \
  'write(jpeg,60)' dec '{min}' 'select(y)'
```

## Apply a Laplacian kernel

Apply a 3×3 Laplacian to measure second derivatives. The kernel weights
the center by −4 and each of its four neighbors by 1. PNG export clips
negative results to zero.
[Discrete Laplace operator on Wikipedia](https://en.wikipedia.org/wiki/Discrete_Laplace_operator#Image_processing)

At an image boundary, `kernel` repeats the nearest border pixel for each
sample outside the image. At the top-left corner, for example, both the
missing neighbor above and the one to the left use the top-left pixel’s
value. The output keeps the original dimensions.

```sh
./rpnimgstacker.py --input input --output output \
  'write(png)' kernel 'matrix(0,1,0;1,-4,1;0,1,0)'
```

## Compress luminance with SVD

For each image, the command keeps the first eight rank-one summands of
the Y plane’s SVD, ordered by descending singular value. It saves the
eight singular values and their corresponding vectors in a `.npz`
archive.

```sh
./rpnimgstacker.py --input input --output output 'writecompressed(8)'
```

Summing those terms reconstructs a rank-at-most-eight
approximation of the luminance image.
[Singular value decomposition on Wikipedia](https://en.wikipedia.org/wiki/Singular_value_decomposition#Image_compression)

After compression, run the reconstruction script from the same directory.

```sh
python reconstructnpz.py
```

The script reads every `.npz` archive in `output/` and writes a grayscale
PNG beside it. For example, `output/sample.npz` becomes `output/sample.png`.
