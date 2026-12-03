Feature: Draw with turtle programs
  The turtle draws on the current image using the current font color.
  A program can repeat drawing commands with a counted loop.

  Scenario: Draw lines whose lengths depend on a loop variable
    Given "drawing.avif" is a 12 by 8 pixel image with a uniform Y value of 160
    And the image uses full-range 8-bit samples
    And the output directory is "output"
    And the turtle color is white
    And the turtle program is:
      """
      for i in range(1, 4):
          penup()
          goto(1, 2*i)
          pendown()
          forward(i)
      """
    When the program runs the turtle program and applies "write(avif)"
    Then "output/drawing.avif" is a 12 by 8 pixel AVIF image
    And the following horizontal runs of Y samples are 255:
      | row | first column | last column |
      | 2   | 1            | 2           |
      | 4   | 1            | 3           |
      | 6   | 1            | 4           |
    And the pixel immediately to the right of each run has a Y value of 160

  Scenario: Reject an unsupported turtle command before processing
    Given "drawing.avif" is a readable input image
    And the operation stack contains these operations from top to bottom:
      | operation                    |
      | turtle(forward(4);unknown()) |
      | write(avif)                  |
    When the program checks the operation stack
    Then it reports "unknown turtle command: unknown"
    And it does not write an output image
