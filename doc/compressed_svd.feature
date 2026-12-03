Feature: Save the leading singular values of an image
  A compressed archive stores the selected SVD factors for the Y plane.
  Those factors can reconstruct a grayscale approximation of the image.

  Scenario: Save the two largest singular values and their vectors
    Given the input file list contains only "luma.avif"
    And its Y plane has these samples:
      | 80 | 0  | 0  | 0 |
      | 0  | 40 | 0  | 0 |
      | 0  | 0  | 20 | 0 |
    And the output directory is "output"
    And the operation stack contains only "writecompressed(2)"
    When the program processes the input file list
    Then "output/luma.npz" contains the arrays "U", "S", and "Vt"
    And "S" contains the values 80 and 40 in that order
    And "U" is a 3 by 2 matrix and "Vt" is a 2 by 4 matrix
    And reconstructing the Y plane from those factors gives:
      | 80 | 0  | 0 | 0 |
      | 0  | 40 | 0 | 0 |
      | 0  | 0  | 0 | 0 |
    And the program reports "Wrote luma.npz (rank 2)."

  Scenario: Reject a rank larger than the smaller image dimension
    Given "luma.avif" is 4 pixels wide and 3 pixels high
    And the operation stack contains only "writecompressed(4)"
    When the program processes the input file list
    Then it reports "rank must be between 1 and 3"
    And it does not write an NPZ archive
