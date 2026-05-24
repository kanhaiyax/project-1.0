try:
    from ctransformers import AutoModelForCausalLM
    print("CTransformers imported successfully")
except Exception as e:
    print("CTransformers import failed:", e)
