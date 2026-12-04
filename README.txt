Anime Studio — worker propio de RunPod Serverless
================================================

Backend privado para los workflows de la suite local Anime Studio.
H3 es la rama principal de vídeo. Wan Animate 2 permite comparar actuaciones;
Qwen y FLUX sirven sus módulos de imagen. Los workflows se envían por petición.

No contiene fotos, imágenes del personaje, vídeos, pesos ni claves de acceso.
Las referencias privadas viajan con cada petición autenticada del propietario.

ESTADO DE VALIDACIÓN
20 pruebas del proyecto local superadas, incluido transporte Serverless con
respuestas simuladas. El contenedor todavía no se ha construido y NO se ha
verificado un render real en RunPod. Este repositorio no prueba compatibilidad
de memoria, rendimiento ni calidad visual de los modelos en una GPU de nube.

DESPLIEGUE
RunPod: Serverless → New Endpoint → GitHub Repo → este repositorio.
Dockerfile en la raíz; contexto de construcción en la raíz del repositorio.
Usar Queue, Active workers=0, Max workers=1, un GPU por worker.
Perfil inicial STUDIO_PROFILE=nube48, GPU de 48 GB y host compatible con CUDA 13.
Para el primer ensayo se recomienda Global Volume en /runpod-volume: primeros
100 GB de almacenamiento gratuitos por cuenta; operaciones de lectura/escritura
facturadas aparte. STUDIO_STORAGE=global ya está en la imagen. Se evita renombrado
atómico, locks y chmod en la caché. Mantener Max workers=1 durante la prueba.
La primera rama H3 descarga 52,5 GB; todo el catálogo suma 132 GB.
Ver serverless/LEEME.txt para configuración, almacenamiento y primera prueba.

Un Network Volume alternativo tiene coste por capacidad mientras exista; con
Global Volume se cobran operaciones y almacenamiento por encima de la cuota gratis.
Los workers consumen créditos durante arranque, ejecución y espera de apagado.
Revisar el gasto en la cuenta correcta después de una sola prueba.

DATOS Y LICENCIAS
Los ejemplos originales y el personaje permanecen en la suite local.
vendor/PROVENANCE.txt documenta los componentes y correcciones reutilizados.
Las licencias de los modelos y dependencias siguen siendo las de sus autores.
