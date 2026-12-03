Feature: Process images with an ordered operation stack
  The program applies the same stack to each image in the input list.
  Each operation receives the result of the operation above it.
  When write(avif) is the last operation, the program writes the
  resulting image as AVIF in the configured output directory.

  # Assumptions
  # - The scenarios use readable images, an existing writable output directory,
  #   and distinct output filenames. Failure and collision handling are unspecified.
  # - Output filenames preserve the input basename and replace only its final
  #   extension with .avif. The input directory path is discarded.
  # - In these examples, rotate(90) means a clockwise quarter-turn.
  #   crop(x, y, width, height) uses pixels measured from the current
  #   image's upper-left corner. The operation syntax describes behavior.

  Scenario: Apply operations from top to bottom
    Given the input file list contains only "landscape.png"
    And "landscape.png" is 120 pixels wide and 80 pixels high
    And the output directory is "output"
    And the operation stack contains these operations from top to bottom:
      | operation           |
      | rotate(90)          |
      | crop(0, 0, 80, 120) |
      | write(avif)         |
    When the program processes the input file list
    Then "output/landscape.avif" is a valid AVIF image
    And the output image is 80 pixels wide and 120 pixels high

  Scenario: Apply the same stack to every image in the list
    Given the input file list contains these images:
      | file       | width | height |
      | first.png  | 120   | 80     |
      | second.jpg | 90    | 60     |
    And the output directory is "output"
    And the operation stack contains these operations from top to bottom:
      | operation   |
      | rotate(90)  |
      | write(avif) |
    When the program processes the input file list
    Then the following files exist and decode as AVIF images with these dimensions:
      | file               | width | height |
      | output/first.avif  | 80    | 120    |
      | output/second.avif | 60    | 90     |

  Scenario: Sum the batch and write once with the last contributing filename
    Given the input files are processed in this order:
      | file       | Y sample value |
      | first.avif | 130            |
      | last.avif  | 170            |
    And the images have matching dimensions and color formats
    And every U and V sample in both images is 128
    And the output directory is "output"
    And the operation stack contains these operations from top to bottom:
      | operation        |
      | select(y)        |
      | 20               |
      | inc              |
      | [add:writelater] |
      | deselect         |
      | {count}          |
      | div              |
      | write(avif)      |
    When the program processes the input file list
    Then both images contribute their current samples to one running sum
    And the operations below "[add:writelater]" run once on that sum
    And the only output is the valid AVIF image "output/last.avif"
    And every Y sample in the output is 170
    And every U and V sample in the output is 128
    And the program reports "Wrote 1 file."

  Scenario Outline: Name the output using the input filename
    Given the input file list contains only "<input>"
    And the output directory is "output"
    And the operation stack contains only "write(avif)"
    When the program processes the input file list
    Then "<output>" is a valid AVIF image

    Examples:
      | input                    | output                    |
      | photos/portrait.JPG      | output/portrait.avif      |
      | scans/cover.final.png    | output/cover.final.avif   |
      | scans/holiday photo.jpeg | output/holiday photo.avif |
