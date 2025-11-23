#!/bin/bash
# Helper script to setup assimp for pyassimp on macOS

echo "Setting up assimp for pyassimp..."

# Check if assimp is installed via Homebrew
if [ -f "/opt/homebrew/lib/libassimp.dylib" ]; then
    ASSIMP_LIB="/opt/homebrew/lib/libassimp.dylib"
elif [ -f "/usr/local/lib/libassimp.dylib" ]; then
    ASSIMP_LIB="/usr/local/lib/libassimp.dylib"
else
    echo "Error: assimp not found. Please install it with: brew install assimp"
    exit 1
fi

# Create /usr/local/lib if it doesn't exist
if [ ! -d "/usr/local/lib" ]; then
    echo "Creating /usr/local/lib directory..."
    sudo mkdir -p /usr/local/lib
fi

# Create symlink if it doesn't exist
if [ ! -f "/usr/local/lib/libassimp.dylib" ] && [ "$ASSIMP_LIB" != "/usr/local/lib/libassimp.dylib" ]; then
    echo "Creating symlink..."
    sudo ln -s "$ASSIMP_LIB" /usr/local/lib/libassimp.dylib
    echo "✓ Symlink created successfully!"
else
    echo "✓ assimp library already available in /usr/local/lib"
fi

echo "Done! You can now use the FBX loader."