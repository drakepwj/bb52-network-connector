TERRAFORM = terraform
PYTHON = python3
LAMBDA_SRC = src/lambda
SHARED_SRC = src/shared
PACKAGE_DIR = build
ZIP = $(PACKAGE_DIR)/function.zip

.PHONY: init plan apply destroy package lint clean

init:
	$(TERRAFORM) -chdir=terraform init -backend-config=backend.hcl

plan:
	$(TERRAFORM) -chdir=terraform plan

apply:
	$(TERRAFORM) -chdir=terraform apply

destroy:
	$(TERRAFORM) -chdir=terraform destroy

# Builds build/function.zip, which Terraform deploys. Run before plan or apply.
package: clean
	mkdir -p $(PACKAGE_DIR)/stage
	cp $(LAMBDA_SRC)/*.py $(PACKAGE_DIR)/stage/
	mkdir -p $(PACKAGE_DIR)/stage/shared
	cp $(SHARED_SRC)/*.py $(PACKAGE_DIR)/stage/shared/
	touch $(PACKAGE_DIR)/stage/shared/__init__.py
	cd $(PACKAGE_DIR)/stage && zip -rq ../function.zip .
	@echo "built $(ZIP)"

lint:
	$(PYTHON) -m py_compile $(LAMBDA_SRC)/*.py $(SHARED_SRC)/*.py

clean:
	rm -rf $(PACKAGE_DIR)
