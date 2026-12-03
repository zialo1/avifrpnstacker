Feature: Choose a random hue from Edith Jeanblanc Miller’s eleven-hue system
  The randommillerhue command pushes a color name onto the value stack.
  The fontcolor command can use that name for drawing.

  Scenario: Use a randomly chosen Miller hue as the drawing color
    Given "drawing.avif" is a readable color image
    And the operation stack contains these operations from top to bottom:
      | operation             |
      | randommillerhue       |
      | fontcolor             |
      | turtle(forward(3))    |
      | write(avif)           |
    When the program processes the input file list
    Then the chosen color name is one of these Miller hues:
      | hue           |
      | red           |
      | red-orange    |
      | yellow-orange |
      | yellow        |
      | yellow-green  |
      | green         |
      | blue-green    |
      | turquoise     |
      | blue          |
      | purple        |
      | red-purple    |
    And the turtle stroke uses that color in the output image

  Scenario: Reuse the hue sequence across a batch and use black after eleven picks
    Given the input list contains two readable images
    And the operation stack executes "randommillerhue" thirteen times
    When the program processes both images with the same stack
    Then each of the first eleven occurrences picks a different Miller hue
    And the twelfth and thirteenth occurrences both push "black"
    And each occurrence pushes the same color name for both images
