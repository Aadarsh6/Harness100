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

export function useSession(sessionId) {
  return useQuery({
    queryKey: ["session", sessionId],

    queryFn: () => api.getSession(sessionId),

    enabled: Boolean(sessionId),

    refetchInterval: (query) => {
      const status = query.state.data?.status;

      if (
        ["completed", "failed", "cancelled"].includes(status)
      ) {
        return false;
      }

      return 2000;
    },
  });
}