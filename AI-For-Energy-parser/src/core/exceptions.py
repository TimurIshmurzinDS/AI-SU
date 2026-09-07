class HydroDataError(Exception):
    """Base project exception."""


class UnsupportedFormatError(HydroDataError):
    pass


class FormatDetectionError(HydroDataError):
    pass


class IngestionError(HydroDataError):
    pass


class ParserError(HydroDataError):
    pass


class ValidationError(HydroDataError):
    pass