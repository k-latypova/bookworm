class BookAssistantError(Exception):
    pass

class BookNotFoundError(BookAssistantError):
    pass


class InvalidUploadError(BookAssistantError):
    pass


class UploadTooLargeError(InvalidUploadError):
    pass


class UnsupportedUploadError(InvalidUploadError):
    pass


class UnreadableUploadError(InvalidUploadError):
    pass

class NoBookContextError(BookAssistantError):
    pass

class MessageNotFoundError(BookAssistantError):
    pass


class SearchUnavailableError(BookAssistantError):
    pass


class ProviderError(BookAssistantError):
    def __init__(self, provider: str):
        self.provider = provider
        super().__init__(provider)


class ProviderTimeoutError(ProviderError):
    pass

