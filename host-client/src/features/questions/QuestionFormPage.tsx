import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { questionSchema, type QuestionForm } from "./types";
import { createQuestion, fetchQuestion, updateQuestion } from "./api";

export function QuestionFormPage() {
  const { id } = useParams();
  const isEditing = !!id;
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const { data: existing } = useQuery({
    queryKey: ["questions", id],
    queryFn: () => fetchQuestion(Number(id)),
    enabled: isEditing,
  });

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<QuestionForm>({
    resolver: zodResolver(questionSchema),
    defaultValues: {
      questionType: "multiple_choice",
      points: 100,
      timeLimitSeconds: 20,
    },
  });

  useEffect(() => {
    if (existing) reset(existing);
  }, [existing, reset]);

  const mutation = useMutation({
    mutationFn: (data: QuestionForm) =>
      isEditing ? updateQuestion(Number(id), data) : createQuestion(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["questions"] });
      navigate("/");
    },
  });

  return (
    <div className="mx-auto max-w-xl p-6">
      <h1 className="mb-6 text-xl font-semibold">
        {isEditing ? "Edit Question" : "New Question"}
      </h1>

      <form
        onSubmit={handleSubmit((data) => mutation.mutate(data))}
        className="space-y-4"
      >
        <div>
          <label className="mb-1 block text-sm font-medium">Prompt</label>
          <textarea
            {...register("prompt")}
            rows={3}
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
          />
          {errors.prompt && (
            <p className="mt-1 text-sm text-red-600">{errors.prompt.message}</p>
          )}
        </div>

        <div>
          <label className="mb-1 block text-sm font-medium">Type</label>
          <select
            {...register("questionType")}
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          >
            <option value="multiple_choice">Multiple choice</option>
            <option value="true_false">True / False</option>
            <option value="text">Text answer</option>
          </select>
        </div>

        <div>
          <label className="mb-1 block text-sm font-medium">
            Correct Answer
          </label>
          <input
            {...register("correctAnswer")}
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          />
          {errors.correctAnswer && (
            <p className="mt-1 text-sm text-red-600">
              {errors.correctAnswer.message}
            </p>
          )}
        </div>

        <div className="flex gap-4">
          <div className="flex-1">
            <label className="mb-1 block text-sm font-medium">Points</label>
            <input
              type="number"
              {...register("points")}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="flex-1">
            <label className="mb-1 block text-sm font-medium">
              Time Limit (s)
            </label>
            <input
              type="number"
              {...register("timeLimitSeconds")}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
            />
          </div>
        </div>

        {mutation.isError && (
          <p className="text-sm text-red-600">
            Something went wrong saving this question.
          </p>
        )}

        <div className="flex gap-2">
          <button
            type="submit"
            disabled={isSubmitting}
            className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {isSubmitting ? "Saving…" : "Save"}
          </button>
          <button
            type="button"
            onClick={() => navigate("/")}
            className="rounded-md border border-gray-300 px-4 py-2 text-sm hover:bg-gray-100"
          >
            Cancel
          </button>
        </div>
      </form>
    </div>
  );
}
