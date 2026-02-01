class DropflowError(Exception):
    """Base class for all Dropflow errors."""
    def __init__(self, message="An error occurred in Dropflow"):
        self.message = message
        super().__init__(self.message)
    

class ExternalServiceError(DropflowError):
    """Raised when an external service returns an error."""
    def __init__(self, service_name, message="An error occurred with an external service"):
        self.service_name = service_name
        self.message = f"{message}: {service_name}"
        super().__init__(self.message)
    

class EbayAPIError(ExternalServiceError):
    """Raised when the eBay API returns an error."""
    def __init__(self, message="An error occurred with the eBay API"):
        super().__init__("eBay API", message)
        
class AmazonScrapeError(ExternalServiceError):
    """Raised when there is an error scraping Amazon."""
    def __init__(self, message="An error occurred while scraping Amazon"):
        super().__init__("Amazon Scraper", message)

class ValidationError(DropflowError):
    """Raised when input validation fails."""
    pass

class SystemFailure(DropflowError):
    """Raised when there is a system-related failure."""
    pass

class DatabaseError(SystemFailure):
    """Raised when there is a database-related error."""
    