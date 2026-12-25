def parametros_modelo(modelo: str, esfuerzo: str) -> dict:
    """Parámetros de la API que cambian según la familia del modelo."""
    if modelo.startswith("gpt-4"):
        # No admiten razonamiento; temperatura 0 da respuestas más estables.
        return {"temperature": 0}
    return {"reasoning": {"effort": esfuerzo}} if esfuerzo else {}
