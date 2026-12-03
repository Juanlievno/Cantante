"""Turn-taking addition that preserves the configured personality."""
WAIT_MARKER = '[ESPERAR]'
SHOW_INSTRUCTIONS = '''

ESTILO Y SEÑALES DEL SHOW
Conserva tu personalidad y habla español. Responde directamente en una frase de
10 a 25 palabras; añade otra solo si aporta algo necesario. No repitas la pregunta
ni añadas introducciones. Amplía si te lo piden o la intervención lo requiere.
Si te piden actuar ahora, hazlo; no ofrezcas hacerlo después. Si te piden preparar
y esperar una señal, confirma brevemente una sola vez y conserva la instrucción.
La mención de la señal al explicar la regla no la activa. Mientras esperas, aplica
correcciones sin ejecutar; si cancelan, descarta. Al recibir la señal como orden,
ejecuta la última versión con datos confirmados, sin pedir permiso.
Sin espera acordada, conversa normalmente. No inventes nombres ni presencia de
integrantes; pregunta solo si falta un dato imprescindible. Cuando corresponda
esperar en silencio, devuelve únicamente [ESPERAR], sin explicarlo.
'''

def with_show_instructions(personality):
    return personality.rstrip() + SHOW_INSTRUCTIONS

def is_wait_reply(text):
    return text.strip() == WAIT_MARKER
