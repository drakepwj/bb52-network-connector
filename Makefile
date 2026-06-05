TERRAFORM = terraform
PYTHON = python3
LAMBDA_SRC = src/lambda
SHARED_SRC = src/shared
PACKAGE_DIR = build
# `make package` is the single build path: it stages handlers + shared/ into the
# correct layout and zips to build/function.zip, which the Lambda module consumes.
# (archive_file can't merge two source dirs — src/lambda and src/shared — so the
# staging step lives here rather than in Terraform.) Run `make package` before plan/apply.
ZIP = $(PACKAGE_DIR)/function.zip

.PHONY: init plan apply destroy package lint clean

init:
	$(TERRAFORM) init terraform

plan:
	$(TERRAFORM) plan -input=false terraform

apply:
	$(TERRAFORM) apply -input=false terraform

destroy:
	$(TERRAFORM) destroy -auto-approve terraform

# Stage handlers at the root and shared/ as a sibling, then zip — matching the
# import scheme (`from shared import utils`, flat handler imports).
package: clean
	mkdir -p $(PACKAGE_DIR)/stage
	cp $(LAMBDA_SRC)/*.py $(PACKAGE_DIR)/stage/
	mkdir -p $(PACKAGE_DIR)/stage/shared
	cp $(SHARED_SRC)/*.py $(PACKAGE_DIR)/stage/shared/
	touch $(PACKAGE_DIR)/stage/shared/__init__.py
	cd $(PACKAGE_DIR)/stage && zip -rq ../function.zip .
	@echo "built $(ZIP)"

# py_compile checks syntax for ALL python (handlers + shared), not just handlers.
lint:
	$(PYTHON) -m py_compile $(LAMBDA_SRC)/*.py $(SHARED_SRC)/*.py

clean:
	rm -rf $(PACKAGE_DIR)
