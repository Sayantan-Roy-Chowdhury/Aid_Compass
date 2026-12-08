.PHONY: test package

test:
	python3 -m pytest tests

package:
	python3 scripts/package_skills.py
