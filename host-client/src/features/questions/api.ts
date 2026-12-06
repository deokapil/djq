import { apiClient } from "@/api/client";
import type { Question, QuestionForm } from "./types";

export async function fetchQuestions(): Promise<Question[]> {
  const res = await apiClient.get<Question[]>("/host/questions");
  return res.data;
}

export async function fetchQuestion(id: number): Promise<Question> {
  const res = await apiClient.get<Question>(`/host/questions/${id}`);
  return res.data;
}

export async function createQuestion(data: QuestionForm): Promise<Question> {
  const res = await apiClient.post<Question>("/host/questions", data);
  return res.data;
}

export async function updateQuestion(
  id: number,
  data: QuestionForm
): Promise<Question> {
  const res = await apiClient.patch<Question>(`/host/questions/${id}`, data);
  return res.data;
}

export async function deleteQuestion(id: number): Promise<void> {
  await apiClient.delete(`/host/questions/${id}`);
}
