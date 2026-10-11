"""Provider failure receipts cross the application port without provider secrets."""
from ...domain.research_contracts import ResearchContractError


class ResearchProviderFailure(ResearchContractError):
    def __init__(self, code, *, usage=None, receipt=None):
        super().__init__(code, "Research provider did not produce an accepted bounded result")
        self.usage, self.receipt = usage, receipt or {}
