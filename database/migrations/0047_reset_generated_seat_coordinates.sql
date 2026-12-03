UPDATE seats
SET x_pos = NULL, y_pos = NULL
WHERE section_name = 'Main Seating'
  AND (x_pos IS NOT NULL OR y_pos IS NOT NULL);