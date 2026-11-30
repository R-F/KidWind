Question packs can be placed in config/question_packs/ and selected from the admin screen.

Use descriptive filenames, for example:
- harry-potter-quiz.json
- electrical-engineering-basics.json
- family-trivia-night.json

Supported structures:
1) A plain JSON array of question objects.
2) An object with optional metadata and a questions array:

{
  "name": "Harry Potter Quiz",
  "description": "A themed pack for six-player classroom play.",
  "questions": [
    {
      "id": "hp_001",
      "type": "multiple_choice",
      "question": "Which house uses a badger as its symbol?",
      "choices": [
        {"id": "a", "text": "Gryffindor"},
        {"id": "b", "text": "Hufflepuff"},
        {"id": "c", "text": "Ravenclaw"},
        {"id": "d", "text": "Slytherin"}
      ],
      "correct_choice_id": "b",
      "explanation": "Hufflepuff uses the badger."
    }
  ]
}
