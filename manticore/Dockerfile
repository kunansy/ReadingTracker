ARG MANTICORE_VERSION=32.1.3

FROM manticoresearch/manticore:${MANTICORE_VERSION}

# The image ships the ru and en lemmatizer dictionaries, the columnar library and Buddy.
RUN apt-get update && \
    apt-get upgrade -y && \
    apt-get clean && \
    apt-get autoclean && \
    rm -rf /var/lib/apt/lists/*
