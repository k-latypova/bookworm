class BookAssistantError(Exception):
    pass

class BookNotFoundError(BookAssistantError):
    pass

class NoBookContextError(BookAssistantError):
    pass

class MessageNotFoundError(BookAssistantError):
    pass

