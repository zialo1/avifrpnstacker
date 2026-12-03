Feature: Apply convolution kernels to image samples
  The matrix command pushes weights onto the value stack.
  The kernel command pops a matrix and applies it to the selected channels.

  Scenario: Apply a Laplacian with repeated border samples
    Given "corners.avif" is a full-range 8-bit image with these Y samples:
      | 10 | 20 |
      | 30 | 40 |
    And the output directory is "output"
    And the operation stack contains these operations from top to bottom:
      | operation                   |
      | select(y)                   |
      | matrix(0,1,0;1,-4,1;0,1,0)   |
      | kernel                      |
      | write(avif)                 |
    When the program processes the input file list
    Then the kernel uses the nearest border sample for positions outside the image
    And the Y samples before export are:
      | 30  | 10  |
      | -10 | -30 |
    And "output/corners.avif" is 2 pixels wide and 2 pixels high
    And the exported Y samples are:
      | 30 | 10 |
      | 0  | 0  |

  Scenario: Reject a kernel command without a matrix
    Given "corners.avif" is a readable input image
    And the operation stack contains these operations from top to bottom:
      | operation   |
      | kernel      |
      | write(avif) |
    When the program checks the operation stack
    Then it reports "a matrix is required on the stack"
    And it does not write an output image
