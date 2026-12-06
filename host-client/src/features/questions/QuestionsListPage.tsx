import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { deleteQuestion, fetchQuestions } from "./api";
import { useAuth } from "@/auth/AuthContext";

export function QuestionsListPage() {
  const { logout } = useAuth();
  const queryClient = useQueryClient();

  const { data: questions, isLoading, isError } = useQuery({
    queryKey: ["questions"],
    queryFn: fetchQuestions,
  });

  const deleteMutation = useMutation({
    mutationFn: deleteQuestion,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["questions"] });
    },
  });

  return (
    <div className="mx-auto max-w-3xl p-6">
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Questions</h1>
        <div className="flex gap-2">
          <Link
            to="/questions/new"
            className="rounded-md bg-blue-600 px-3 py-2 text-sm font-medium text-white hover:bg-blue-700"
          >
            + New Question
          </Link>
          <button
            onClick={logout}
            className="rounded-md border border-gray-300 px-3 py-2 text-sm hover:bg-gray-100"
          >
            Log out
          </button>
        </div>
      </div>

      {isLoading && <p className="text-gray-500">Loading questions…</p>}
      {isError && (
        <p className="text-red-600">Could not load questions. Try again.</p>
      )}

      <ul className="divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
        {questions?.map((q) => (
          <li key={q.id} className="flex items-center justify-between p-4">
            <div>
              <p className="font-medium">{q.prompt}</p>
              <p className="text-sm text-gray-500">
                {q.questionType} · {q.points} pts · {q.timeLimitSeconds}s
              </p>
            </div>
            <div className="flex gap-2">
              <Link
                to={`/questions/${q.id}`}
                className="text-sm text-blue-600 hover:underline"
              >
                Edit
              </Link>
              <button
                onClick={() => {
                  if (confirm("Delete this question?")) {
                    deleteMutation.mutate(q.id);
                  }
                }}
                className="text-sm text-red-600 hover:underline"
              >
                Delete
              </button>
            </div>
          </li>
        ))}
        {questions?.length === 0 && (
          <li className="p-4 text-sm text-gray-500">No questions yet.</li>
        )}
      </ul>
    </div>
  );
}
