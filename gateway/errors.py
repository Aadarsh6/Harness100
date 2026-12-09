class ProviderError(Exception):

    def __init__(self, code, retryable=False, retry_after=None):

        super().__init__(code)

        self.code = code
        self.retryable = retryable
        self.retry_after = retry_after