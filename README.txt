Anime Studio — worker propio de RunPod Serverless
================================================

Backend privado para los workflows de la suite local Anime Studio.
H3 es la rama principal de vídeo. Wan Animate 2 permite comparar actuaciones;
Qwen y FLUX sirven sus módulos de imagen. Los workflows se envían por petición.

No contiene fotos, imágenes del personaje, vídeos, pesos ni claves de acceso.
Las referencias privadas viajan con cada petición autenticada del propietario.

ESTADO DE VALIDACIÓN
17 pruebas del proyecto local superadas, incluido transporte Serverless con
respuestas simuladas. El contenedor todavía no se ha construido y NO se ha
verificado un render real en RunPod. Este repositorio no prueba compatibilidad
de memoria, rendimiento ni calidad visual de los modelos en una GPU de nube.

DESPLIEGUE
RunPod: Serverless → New Endpoint → GitHub Repo → este repositorio.
Dockerfile en la raíz; contexto de construcción en la raíz del repositorio.
Usar Queue, Active workers=0, Max workers=1, un GPU por worker.
Perfil inicial STUDIO_PROFILE=nube48, GPU de 48 GB y host compatible con CUDA 13.
Necesita volumen persistente montado en /runpod-volume para la caché de modelos.
La primera rama H3 descarga 52,5 GB; todo el catálogo suma 132 GB.
Ver serverless/LEEME.txt para configuración, almacenamiento y primera prueba.

El volumen tiene coste mientras exista. Los workers consumen créditos durante
arranque, ejecución y espera de apagado. Revisar la tarifa en la cuenta correcta.

DATOS Y LICENCIAS
Los ejemplos originales y el personaje permanecen en la suite local.
vendor/PROVENANCE.txt documenta los componentes y correcciones reutilizados.
Las licencias de los modelos y dependencias siguen siendo las de sus autores.
