"""Module containing package specific exceptions."""


class MealsError(Exception):
    """Base class for all Meals errors."""

    message: str


class UserAlreadyExistsError(MealsError):
    def __init__(self, message: str = "User already exists. Choose a different user name.") -> None:
        """Initialise with the default message."""
        self.message = message
        super().__init__(self.message)


class RecipeAlreadyExistsError(MealsError):
    def __init__(self, message: str = "Recipe already exists. Choose a different name.") -> None:
        """Initialise with the default message."""
        self.message = message
        super().__init__(self.message)


class RecipeDoesNotExistError(MealsError):
    def __init__(self, message: str = "Recipe does not exist. Use the create endpoint.") -> None:
        """Initialise with the default message."""
        self.message = message
        super().__init__(self.message)


class TimingAlreadyExistsError(MealsError):
    def __init__(self, message: str = "A timing set with that name already exists.") -> None:
        """Initialise with the default message."""
        self.message = message
        super().__init__(self.message)


class TimingDoesNotExistError(MealsError):
    def __init__(self, message: str = "Timing set does not exist.") -> None:
        """Initialise with the default message."""
        self.message = message
        super().__init__(self.message)
