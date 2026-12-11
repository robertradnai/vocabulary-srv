SQLALCHEMY_DATABASE_URI = "postgresql://vocabulary_test:vocabulary_test@localhost/vocabulary_test"
# The front end's default build (ng serve) logs in against the development
# user pool (Q84); without these, its Cognito tokens would be anonymous here.
AWS_COGNITO_ISSUER = "https://cognito-idp.eu-central-1.amazonaws.com/eu-central-1_qeZgk8OhE"
AWS_COGNITO_USER_POOL_CLIENT_ID = "6efqb7ohe8c27ebfc76gn6gcmh"
# No SECRET_KEY: live_test.py runs in development mode, where the app generates one.
