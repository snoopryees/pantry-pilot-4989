# Resources

## Receipt reader (Donut)
- Donut fine-tuned on CORD (test this on our receipts first): https://huggingface.co/naver-clova-ix/donut-base-finetuned-cord-v2
- Donut base model: https://huggingface.co/naver-clova-ix/donut-base
- Donut GitHub: https://github.com/clovaai/donut
- CORD v2 dataset (~1000 labelled receipts): https://huggingface.co/datasets/naver-clova-ix/cord-v2
- Fine-tuning notebooks: https://github.com/NielsRogge/Transformers-Tutorials/tree/master/Donut
- Label Studio (labelling our receipts): https://labelstud.io/

## Grocery detector (YOLO)
- Ultralytics docs: https://docs.ultralytics.com/
- Ultralytics GitHub: https://github.com/ultralytics/ultralytics
- YOLO paper: https://arxiv.org/abs/1506.02640
- Roboflow Universe (search "grocery" for datasets with boxes): https://universe.roboflow.com/
  - Example: https://universe.roboflow.com/object-detection-using-yolov5-small-version/grocery-items-mbedj
- Grocery Store Dataset (no boxes, so not enough for YOLO on its own): https://github.com/marcusklasson/GroceryStoreDataset
- Fresh vs rotten fruit (freshness stretch goal): https://www.kaggle.com/datasets/sriramr/fruits-fresh-and-rotten-for-classification

## Lookups / expiry
- Open Food Facts API (barcode lookup): https://openfoodfacts.github.io/documentation/docs/Product-Opener/api/tutorial-off-api/
- USDA FoodKeeper data (shelf life): https://catalog.data.gov/dataset/fsis-foodkeeper-data
- PLU codes for loose produce: https://www.ifpsglobal.com/plu-codes

## Recipes
- TheMealDB API: https://www.themealdb.com/api.php
- RecipeNLG (2M+ recipes): https://recipenlg.cs.put.poznan.pl/

## Agent / LLMs
- LangGraph: https://docs.langchain.com/oss/python/releases/langgraph-v1
- Groq rate limits: https://console.groq.com/docs/rate-limits
- Gemini rate limits: https://ai.google.dev/gemini-api/docs/rate-limits
- Ollama: https://ollama.com/

## Design
- Figma wireframes: https://www.figma.com/design/peeNod0Dad1yoZXPdeTokI/PantryPilot-Wireframes

## Stats from the proposal
- Love Food Hate Waste Canada: https://lovefoodhatewaste.ca/about/food-waste/
- City of Toronto food waste: https://www.toronto.ca/services-payments/water-environment/live-green-toronto/rethink-food/food-waste/
- Second Harvest, *The Avoidable Crisis of Food Waste: Update* (Oct 2024), source of the landing page's 46% stat: https://www.secondharvest.ca/post/new-report-from-second-harvest-reveals-canadas-58-billion-food-waste-problem
