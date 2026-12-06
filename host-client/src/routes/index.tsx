import { Routes, Route } from "react-router-dom";
import { ProtectedRoute } from "@/auth/ProtectedRoute";
import { LoginPage } from "@/auth/LoginPage";
import { QuestionsListPage } from "@/features/questions/QuestionsListPage";
import { QuestionFormPage } from "@/features/questions/QuestionFormPage";

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route element={<ProtectedRoute />}>
        <Route path="/" element={<QuestionsListPage />} />
        <Route path="/questions/new" element={<QuestionFormPage />} />
        <Route path="/questions/:id" element={<QuestionFormPage />} />
      </Route>
    </Routes>
  );
}
