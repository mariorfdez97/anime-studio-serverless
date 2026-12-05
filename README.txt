Anime Studio — primeras pruebas de personajes, ComfyUI Serverless 48 GB
=====================================================================

Configuración actual: Klein 9B FP8 + QuadView y Qwen Image Edit 2511 FP8.
Sin Network Volume, sin Global Volume y sin descargar pesos en el worker.
Dockerfile / Dockerfile.klein: Klein. Dockerfile.qwen: Qwen.
Cada uno es un endpoint independiente. Probar uno después del otro.

RunPod admite un repositorio cached por endpoint y descarga todo su contenido.
El modelo principal se lee de la caché gestionada de Hugging Face, fijado a una
revisión concreta. Los auxiliares públicos (codificador, VAE y LoRA QuadView)
se descargan y verifican al CONSTRUIR la imagen. No se usa un volumen propio.
Esto aumenta el tamaño del contenedor: no elimina su primera descarga ni la
carga de pesos en RAM/VRAM. FlashBoot puede ayudar, sin garantizar latencia cero.
Si falta caché o algún archivo, el handler falla sin descargarlo por su cuenta.

No contiene referencias personales, claves ni pesos. Los ejemplos de workflows
son públicos; las referencias se adjuntan solo a la petición privada de prueba.
No hay LoRA de identidad entrenada. QuadView es una LoRA de distribución de ficha.

Ver serverless/LEEME.txt para todos los pasos y el presupuesto.
Los tests offline no prueban que CUDA cargue estos modelos ni su velocidad
ni semejanza facial en la nube. El primer build/render en nube está pendiente.
