import {
  useQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";

import { api } from "../lib/api";

export function useMetrics() {
  return useQuery({
    queryKey: ["metrics"],
    queryFn: api.metrics,
    refetchInterval: 2000,
  });
}

export function useSessions(params = {}) {
  return useQuery({
    queryKey: ["sessions", params],
    queryFn: () => api.listSessions(params),
    refetchInterval: 3000,
  });
}

export function useCreateSession() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.createSession,

    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["sessions"],
      });

      queryClient.invalidateQueries({
        queryKey: ["metrics"],
      });
    },
  });
}