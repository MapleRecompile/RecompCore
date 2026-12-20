import subprocess


def configure(project,build,env,options):
    src=project/'generated/v083'
    subprocess.run(['emcmake','cmake','-S',project/'runtime','-B',build,'-G','Ninja',
                    '-DCMAKE_EXPORT_COMPILE_COMMANDS=ON','-DREMAPLE_SOURCE_BUILD=ON',f'-DS3_GAME_DIR={src}/wasm',f'-DSEED_DIR={src}/src',
                    '-DV083_STRICT_AOT=OFF','-DV083_SIZE_TRIAL=OFF','-DV083_WRITE_GUARD=OFF',
                    '-DS4_NATIVE_MEDIA=OFF',*options,'-DCMAKE_C_FLAGS=-pthread',
                    '-DCMAKE_CXX_FLAGS=-pthread -fwasm-exceptions -Wno-error'],env=env,check=True)
