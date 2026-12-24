class GenerationError(ValueError):
    def __init__(
        self,
        code: str,
        message: str,
        causa: dict | None = None,
        *,
        ripresa: dict | None = None,
        retry_after_seconds: int | None = None,
        resume_at: str | None = None,
    ):
        super().__init__(message)
        self.code = code
        # Causa strutturata e senza segreti di un errore del fornitore (causa.py); None per gli altri errori.
        self.causa = causa
        # Blocchi salvati per la ripresa ({savedChunks, totalChunks}), scritto da generate() quando il
        # fallimento avviene durante i blocchi di una generazione con ripresa; None negli altri casi.
        self.ripresa = ripresa
        # Attesa tecnica per rate limit (429), calcolata lato server da Retry-After quando disponibile.
        self.retry_after_seconds = retry_after_seconds
        self.resume_at = resume_at
