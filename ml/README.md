# TicketIQ training demo

Run `python ml/train.py` then `python ml/predict.py` from the project root with pandas, scikit-learn and joblib installed. Only load your own local models.

The CSV contains synthetic data. Each of 84 issue titles is paired with four impact descriptions to illustrate how the same issue can have different priorities. Each department has nine training titles and three test titles. Impact phrases are reused within each split. Neither identical titles nor identical descriptions cross splits. Metrics measure performance on this small template exercise only. Priority in particular depends on a few repeated phrases. Validate with independently labeled examples before using predictions for routing. The scripts do not modify Flask or MySQL.
