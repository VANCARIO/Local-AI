import llama_cpp
from llama_cpp import Llama

print("✅ Библиотека llama-cpp-python успешно загружена!")

try:
    # Правильная функция для проверки поддержки GPU в новых версиях
    if llama_cpp.llama_supports_gpu_offload():
        print("✅ УСПЕХ: Библиотека собрана с поддержкой GPU (CUDA). Видеокарта готова к работе!")
    else:
        print("⚠️ ВНИМАНИЕ: Библиотека не поддерживает выгрузку слоев на GPU. Будет использоваться только CPU.")
except Exception as e:
    print(f"❌ Ошибка при проверке GPU: {e}")