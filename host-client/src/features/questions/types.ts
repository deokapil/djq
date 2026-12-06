import { z } from "zod";

export const questionSchema = z.object({
  prompt: z.string().min(3, "Prompt is too short"),
  // Keep this union in sync with whatever question types the Rails model supports
  questionType: z.enum(["multiple_choice", "true_false", "text"]),
  options: z.array(z.string().min(1)).optional(),
  correctAnswer: z.string().min(1, "Correct answer is required"),
  points: z.coerce.number().int().positive().default(100),
  timeLimitSeconds: z.coerce.number().int().positive().default(20),
});

export type QuestionForm = z.infer<typeof questionSchema>;

export interface Question extends QuestionForm {
  id: number;
  createdAt: string;
  updatedAt: string;
}
