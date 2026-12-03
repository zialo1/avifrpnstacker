Feature: Create Fourier view images
  Fourier view adds magnitude and phase plots for each horizontal third
  of the image and marks the corresponding boundaries on the image.

  Scenario: Export the three pairs of plots as a PNG
    Given "spectrum.avif" is 64 pixels wide and 12 pixels high
    And it uses full-range 8-bit samples
    And each horizontal third contains a sine wave with a different frequency:
      | band   | cycles across the image |
      | top    | 8                       |
      | middle | 16                      |
      | bottom | 24                      |
    And the output directory is "output"
    When the program runs with "--fourierview" and no explicit output command
    Then "output/spectrum.png" is 464 pixels wide and 600 pixels high
    And the right-hand panel contains these plot rows:
      | row    | left plot | right plot |
      | top    | magnitude | phase      |
      | middle | magnitude | phase      |
      | bottom | magnitude | phase      |
    And the axes intersect at the center of each plot
    And the two plots in each row have matching horizontal and vertical axis lengths
    And each magnitude plot shows peaks at its band’s frequency
    And horizontal lines with Y value 240 mark rows 4 and 8 of the source image

  Scenario: Keep the height of an image taller than 600 pixels
    Given "tall.avif" is 9 pixels wide and 603 pixels high
    And the output directory is "output"
    When the program runs with "--fourierview" and "write(avif)"
    Then "output/tall.avif" is 409 pixels wide and 603 pixels high
