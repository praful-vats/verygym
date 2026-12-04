# Mutation specification

Derive separate SHA-256 streams from canonical task identity, task version, mutation version, seed, and component name. Represent the full signed 64-bit seed range as decimal strings inside hashed inputs so IEEE 754 JSON number conversion cannot merge distinct integers. Use separate scopes for public data, identifier variation, and fault parameters.

Use separate secret material for hidden challenges. Commit world state and private manifests independently. Serialize timestamp values, identifiers, and record ordering deterministically. Test repeated generation and cross-version separation.
